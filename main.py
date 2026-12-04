"""Servidor de Mi Trabajo: la app y todas sus rutas (FastAPI + Jinja2).

Los datos viven en Postgres (db.py; SQLite solo en tests). Las rutas están
agrupadas por actor, cada grupo con su encabezado de comentario:

  Público y PWA   /, /sw.js, /logo/{id}, verificación pública de credencial,
                  /api/version
  Trabajador      /ingresar, /app/inicio, /app (Tu recibo, Mis aportes,
                  Credencial, Capacitación, Novedades, Trámites),
                  /app/notificaciones, /app/convenio, /api/leer,
                  /api/validar, /api/reportar, /api/enviar-sindicato, ...
  Sindicato       /admin/inicio, /admin (quince pestañas), /admin/dashboard
                  (Panel Sindical + Asistente) y los ABM de padrón,
                  catálogo, contenido, notificaciones, trámites, empleadores
                  y convenio
  Empresa         /ingresar-empresa, /empresa/inicio, /empresa
  Plataforma      /plataforma (sindicatos, módulos, marca, configuración)
  Interno         /entornos (landing con PIN) y /recursos/...

Cada rol tiene su cookie (COOKIES_POR_ROL) y el sindicato de cada request
sale SIEMPRE de la cookie, nunca de un parámetro. El listado completo de
rutas, con rol y descripción, está en la documentación técnica generada
(`recursos/documentacion-tecnica.html`, pestaña Componentes).

Arrancar con:  uvicorn main:app --reload   (ver README.md)
"""

import asyncio
import functools
from sqlalchemy.exc import IntegrityError as _IntegrityErrorXsii
import logging
import os
import re
import unicodedata
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import FastAPI, UploadFile, File, Request, HTTPException, Form, Cookie, Response, Body, Header, Query, Depends
from fastapi import Path as RutaFastAPI
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response as BinResponse, JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from psycopg.errors import NumericValueOutOfRange, QueryCanceled
from sqlalchemy.exc import DataError, OperationalError, TimeoutError as PoolTimeoutError
from sqlmodel import select

import captcha
import correo
import cuit
import encuestas
import esquema
import google_auth
import resumen_diario
import telegram
import precios_ia
import resultados_encuesta
import fechas
import nombre_persona
import formato_ar
import temas
import fotos_tema
import imagenes
import logos
import tu_dia
import tu_dia_fuentes
import geo
import hashlib
import secrets
import db
import auth
import validaciones_tramite
import push
import errores
from errores import ErrorApp
from db import (Area, Concepto, Formula, Reporte, Sindicato, UsuarioSindicato, Trabajador,
                CuentaTrabajador, EnvioSindicato, ReciboVerificado, ConfiguracionPlataforma, Noticia,
                Beneficio, Seccional, ReciboSospechoso, Notificacion, NotificacionDestinatario,
                TipoTramite, CampoTramite, Tramite, RespuestaTramite, NotaTramite, TramiteLog,
                Empleador, CuentaEmpleador, NotificacionEmpleador, NotificacionEmpleadorDestinatario,
                TipoTramiteEmpleador, CampoTramiteEmpleador, TramiteEmpleador, RespuestaTramiteEmpleador,
                NotaTramiteEmpleador, TramiteEmpleadorLog,
                Convenio, DocumentoConvenio, FragmentoConvenio, ConsultaConvenio)
from extractor import (extraer, extraer_aportes, preparar_imagen, resumen_comparable,
                        comparar_lineas, ErrorLectura)
from validador import (texto_tolerancia_alta, validar, detectar_nuevos, detectar_provisorios, buscar_similar,
                        rangos_se_superponen, cuil_no_coincide, cuiles_distintos,
                        error_de_expresion, totales_leidos, clasificacion_vista,
                        cuil_impreso_invalido,
                        generico_de_categoria)
from filigrana import filigrana_svg
from qr import qr_svg, url_verificacion, codigo_efimero, verificar_codigo_efimero, TTL_QR_SEGUNDOS
from semaforo import calcular_semaforo, advertencia_ultimo_deposito
from version import VERSION_TRABAJADOR, VERSION_ADMIN, VERSION_PLATAFORMA, FECHA_VERSION
import entorno
import permisos as permisos_mod
from permisos import SECCION_SUPER_ADMIN
import recursos
import empaquetar
import render_admin
import grilla_bancaria
import consulta_escalas
import convenio_faq
import consulta_convenio_ia
import convenio_fichas
import escalas_controles
import escalas_lectura
import escalas_proceso
import asistente_tramites
import asistente_tramites_ia
import laboratorio_modelos
import afiliacion
import identidad
import fiesta
import mercadopago
import secretos
import ticket_modelos
import listas as listas_mod
import conceptos_carga
import padron_carga
import render_planes
from observabilidad import panel as observabilidad_panel
from observabilidad import hilo_colector
from observabilidad import sentry_panel
from observabilidad import metricas_panel
import sentry_config
import planificador
import preparacion
import lectores
from xsk.motor import tablero as xsk_tablero

# Traza de las acciones del panel del sindicato sobre cuentas de personas
# (restablecer clave, confirmar identidad). Uvicorn no configura el logger raíz
# y por defecto descartaría el INFO: este logger lleva su propio handler para
# que la línea llegue al log de Render. Nunca se escribe la clave temporal.
log = logging.getLogger("mitrabajo.panel")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
from xsk.motor.registro import ErrorRegistro as XSKErrorRegistro
from modulos import MODULOS, MODULOS_INICIALES
import dashboard
import asistente
import rag

import mimetypes
mimetypes.add_type("font/woff2", ".woff2")  # algunos Windows no lo traen registrado -> se servía como text/plain

# Errores no previstos a Sentry, sin datos personales (sentry_config.py). Sin SENTRY_DSN no hace
# nada. Va antes de crear la app para que el SDK se enganche a Starlette desde el principio.
sentry_config.iniciar_desde_el_entorno(entorno.ENTORNO)

app = FastAPI(title="Colm3na — validador de recibos")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Cookies con Secure + SameSite. `Secure` hace que el navegador nunca mande la
# cookie por HTTP. Va prendida en demo, prod y pruebas (los tres se sirven por
# HTTPS en Render) y apagada en `local` (HTTP). El arnés de tests (TestClient
# habla HTTP) la apaga en `pruebas` con COOKIES_HTTP_EN_PRUEBAS=1, variable
# que se ignora en demo y prod (`entorno.cookies_seguras`).
# `SameSite=Lax` acota el envío entre sitios y va en TODOS los entornos. Todo
# set_cookie de sesión o identidad pasa por este helper, nunca `resp.set_cookie`.
COOKIE_SECURE = entorno.cookies_seguras()


def set_cookie_segura(respuesta, nombre, valor, max_age=None, samesite="lax"):
    respuesta.set_cookie(
        nombre, valor, httponly=True, secure=COOKIE_SECURE, samesite=samesite,
        max_age=auth.IDLE_TIMEOUT_SEGUNDOS if max_age is None else max_age)


# Límite de intentos de login (XSK H-0008). Antes ningún login tenía freno:
# se podía tantear claves sin costo. Es un freno por IP, en memoria del
# proceso (mismo criterio que el del PIN de la landing): N fallos seguidos
# desde una IP y ese origen espera. Corrección PARCIAL a propósito: la IP
# sale de X-Forwarded-For, que es falsificable, y el freno robusto de verdad
# es el perímetro (Cloudflare, H-0008/INF-05); esto vuelve inútil el tanteo a
# mano y encarece el automatizado, pero no reemplaza al perímetro.
LOGIN_MAX_FALLOS = int(os.getenv("LOGIN_MAX_FALLOS", "10"))
LOGIN_ESPERA_SEGUNDOS = int(os.getenv("LOGIN_ESPERA_SEGUNDOS", "60"))
_intentos_login: dict[str, list] = {}
# El registro tiene su PROPIA tabla (PLAN_REGISTRO.md, etapa 1): un tanteo de
# CUILes contra el registro no tiene que dejar sin login a quien comparte la IP,
# ni al revés. Mismo mecanismo y mismos umbrales que los logins.
_intentos_registro: dict[str, list] = {}
# Validación en vivo de un campo de trámite (PLAN_LISTAS_VALIDACIONES.md,
# D3): {(cuil, tipo_tramite_id): intentos}. Diez por sesión y formulario, para
# que la respuesta "está / no está en la lista" no sirva para enumerar la
# lista probando DNI. Se limpia al enviar el trámite.
_intentos_en_vivo: dict[tuple, int] = {}
EN_VIVO_MAX_INTENTOS = 10


def _login_bloqueado(request, tabla=None) -> bool:
    import time
    if tabla is None:
        tabla = _intentos_login
    estado = tabla.get(_ip_de(request))
    return bool(estado) and estado[1] > time.time()


def _login_fallo(request, tabla=None) -> None:
    import time
    if tabla is None:
        tabla = _intentos_login
    estado = tabla.setdefault(_ip_de(request), [0, 0.0])
    estado[0] += 1
    if estado[0] >= LOGIN_MAX_FALLOS:
        estado[0] = 0
        estado[1] = time.time() + LOGIN_ESPERA_SEGUNDOS
    if len(tabla) > 5000:      # que la tabla no crezca sin límite
        tabla.clear()


def _login_ok(request, tabla=None) -> None:
    if tabla is None:
        tabla = _intentos_login
    tabla.pop(_ip_de(request), None)


@app.get("/sw.js")
def service_worker():
    """Servido desde la raíz (no /static/sw.js) a propósito: el scope
    maximo permitido de un service worker es la carpeta donde vive el
    archivo -- si estuviera bajo /static/, no podria pedir scope /app."""
    return FileResponse("static/sw.js", media_type="application/javascript",
                         headers={"Service-Worker-Allowed": "/app"})


def _es_navegacion_de_pagina(request: Request) -> bool:
    """True si esto es un <form> de página completa (pide text/html), no una
    llamada fetch/JS -- esas nunca mandan ese Accept y ya saben leer el JSON
    de error (`await r.json()`), no hay que redirigirlas a ningún lado."""
    return "text/html" in request.headers.get("accept", "")


def _panel_de(path: str) -> str | None:
    """A qué pantalla volver según el prefijo de la ruta que falló.
    /empresa y /api/empresa se chequean ANTES que /app y /api genéricos --
    si no, cualquier ruta de la API del empleador (que también empieza con
    /api) caería en la rama de trabajador y redirigiría al login equivocado."""
    if path.startswith("/plataforma"):
        return "/plataforma"
    if path.startswith("/implementacion"):
        return "/implementacion/ingresar"
    if path.startswith("/admin"):
        return "/admin"
    if path.startswith("/empresa") or path.startswith("/api/empresa"):
        return "/ingresar-empresa"
    if path.startswith("/app") or path.startswith("/api"):
        return "/ingresar"
    return None


def _rol_de(path: str) -> str | None:
    """Qué rol de sesión corresponde a esa área -- mismo mapeo que
    _panel_de, para saber qué cookie de sesión mirar."""
    if path.startswith("/plataforma"):
        return "plataforma"
    if path.startswith("/implementacion"):
        return "implementacion"
    if path.startswith("/admin"):
        return "sindicato"
    if path.startswith("/empresa") or path.startswith("/api/empresa"):
        return "empleador"
    if path.startswith("/app") or path.startswith("/api"):
        return "trabajador"
    return None


def _capturar_en_sentry(request: Request, exc: Exception, ref: str, codigo: str) -> None:
    """Manda el error a Sentry con lo mínimo para diagnosticarlo: el patrón de la ruta (no la URL,
    que puede llevar un CUIL), el rol y el ID del sindicato de la sesión, y la referencia que la
    persona ve en pantalla. Nunca lanza."""
    try:
        ruta = getattr(request.scope.get("route"), "path", "") or "(sin ruta)"
        rol, sid = "", None
        for r in COOKIES_POR_ROL:
            ses = sesion_actual(request, r)
            if ses:
                rol, sid = r, ses.get("sid")
                break
        sentry_config.capturar(exc, ruta=ruta, rol=rol, sindicato_id=sid, ref=ref, codigo=codigo)
        # El mismo aviso, al teléfono del equipo (telegram.py): mismos datos que
        # Sentry, sin personas, con freno por código. Sale en otro hilo.
        telegram.avisar_error(codigo=codigo, ref=ref, ruta=ruta, rol=rol,
                              sindicato_id=sid, entorno_nombre=entorno.ENTORNO)
    except Exception:
        pass


@app.exception_handler(Exception)
async def error_no_manejado(request: Request, exc: Exception):
    """Red de seguridad: sin esto, cualquier excepción no prevista devuelve
    el 500 de texto plano de Starlette (no JSON) -- y el frontend, que
    siempre espera JSON (`await r.json()`), explota con "unexpected token"
    en vez de mostrar el banner de error de siempre. No reemplaza arreglar
    la causa real (se loguea completa para poder diagnosticarla después),
    solo evita que una excepción cualquiera tire la pantalla abajo.

    Para un <form> de página completa (no fetch/JS), esto además evita el
    mismo problema que sesion_vencida_o_denegada de acá abajo: un 500 crudo
    reemplazaba TODA la pantalla por el JSON -- "error técnico feo en
    pantalla negra" que un usuario ve igual con la sesión bien, si lo que
    falló fue otra cosa (ej. un hipo transitorio de conexión a la base;
    Postgres en Render puede cerrar conexiones ociosas -- el engine ya usa
    pool_pre_ping + pool_recycle=300 para mitigarlo, pero no elimina un
    error de red puntual en el medio de un request). Se vuelve al panel
    con un aviso en vez del JSON crudo; la excepción se loguea igual."""
    # Referencia corta para poder encontrar ESTE error en el log del
    # servidor: se imprime junto al traceback y se le muestra a la persona.
    # Es lo único que hace rastreable un error que, por definición, no
    # sabíamos que podía pasar (si supiéramos, tendría su propio código en
    # errores.py y no llegaría hasta acá).
    ref = uuid.uuid4().hex[:8]
    codigo = errores.codigo_de_ruta(request.url.path)
    print(f"[{codigo} ref={ref}] {request.method} {request.url.path}")
    traceback.print_exc()
    _capturar_en_sentry(request, exc, ref, codigo)
    if _es_navegacion_de_pagina(request):
        destino = _panel_de(request.url.path)
        if destino:
            return RedirectResponse(f"{destino}?error=guardado&ref={ref}", status_code=303)
    # El mensaje tiene que ser genérico DE VERDAD: este handler cubre TODAS
    # las rutas de la app (recibos, trámites, notificaciones, aportes). Cuando
    # decía "probá con una foto más nítida" mandaba a cualquiera a sacar la
    # foto de nuevo por un error que no tenía nada que ver -- pasó con una
    # fórmula mal cargada, que no se arregla con una foto mejor.
    cuerpo = errores.cuerpo(codigo)
    cuerpo["ref"] = ref
    return JSONResponse(status_code=500, content=cuerpo)


@app.exception_handler(PoolTimeoutError)
async def pool_agotado(request: Request, exc: PoolTimeoutError):
    """No hubo una conexión libre en `db.POOL_TIMEOUT` segundos. Es saturación,
    no un bug del pedido: se contesta 503 con JSON y `Retry-After` en vez del
    500 genérico, así el frontend muestra "servidor ocupado" y no "error
    inesperado", y cada hilo del threadpool queda libre en segundos. Cuelgue de
    Pruebas del 2026-09-18 (docs/chat/2026-09-19-cuelgue-dashboard-conexiones.md).
    Se loguea una línea, no el traceback: en una tormenta son cientos."""
    print(f"[E-SERVIDOR-01] pool de conexiones agotado: {request.method} {request.url.path}")
    return JSONResponse(status_code=503, content=errores.cuerpo("E-SERVIDOR-01"),
                        headers={"Retry-After": str(db.POOL_TIMEOUT)})


@app.exception_handler(OperationalError)
async def error_de_base(request: Request, exc: OperationalError):
    """Un error de la base. Si es que Postgres cortó la consulta por pasarse de
    `statement_timeout` (SQLSTATE 57014) es un 503 explicado; cualquier otro
    error operacional (conexión caída, etc.) sigue el camino de siempre y sale
    por la red de seguridad de excepciones no previstas."""
    if isinstance(getattr(exc, "orig", None), QueryCanceled):
        print(f"[E-SERVIDOR-02] consulta cortada por statement_timeout: "
              f"{request.method} {request.url.path}")
        return JSONResponse(status_code=503, content=errores.cuerpo("E-SERVIDOR-02"),
                            headers={"Retry-After": "5"})
    return await error_no_manejado(request, exc)


@app.exception_handler(DataError)
async def numero_fuera_de_rango(request: Request, exc: DataError):
    """Un id que no cabe en un entero de 32 bits (en la URL o en el cuerpo) no
    puede existir: 404, como cualquier id inexistente. Cualquier otro error de
    datos sigue el camino de las excepciones no previstas."""
    if isinstance(getattr(exc, "orig", None), NumericValueOutOfRange):
        return await sesion_vencida_o_denegada(request, HTTPException(404, "No existe."))
    return await error_no_manejado(request, exc)


class ErrorImagen(HTTPException):
    """Una imagen subida que `imagenes.achicar` rechazó (no es imagen, pesa de
    más, SVG donde no va). 400 con el mensaje de `ImagenInvalida`: en un POST
    de página el handler vuelve al panel con el aviso; en una llamada fetch/JS
    es el JSON de siempre."""

    def __init__(self, mensaje: str):
        super().__init__(400, mensaje)
        self.codigo = "imagen"


def _achicar_o_error(datos: bytes, perfil: str, nombre: str = "") -> dict:
    """`imagenes.achicar` con el error ya como respuesta HTTP."""
    try:
        return imagenes.achicar(datos, perfil, nombre)
    except imagenes.ImagenInvalida as e:
        raise ErrorImagen(str(e))


@app.exception_handler(HTTPException)
async def sesion_vencida_o_denegada(request: Request, exc: HTTPException):
    """Los formularios de /admin y /plataforma son POST de página completa
    (no fetch): si la sesión venció (15 min sin uso) y la ruta responde
    403/401 con el HTTPException de siempre, el navegador reemplazaba TODA
    la pantalla por el JSON crudo de FastAPI -- "error técnico feo en
    pantalla negra" que solo se arreglaba reingresando a mano. Para ese
    caso puntual (sesión inválida o del rol equivocado -- ej. otra pestaña
    logueada como trabajador pisó la cookie que esta pantalla necesitaba,
    ver COOKIES_POR_ROL -- + navegación de página, no una llamada
    fetch/JS) se redirige a la pantalla de login correspondiente en vez de
    mostrar el JSON.

    Y desde el sistema de Áreas, el mismo tratamiento para un 403 con sesión
    VÁLIDA al que le falta el PERMISO (entrada 2 del BACKLOG): con muchos
    más usuarios acotados, la chance de que alguien llegue a un formulario
    que no le corresponde subió bastante, y comerse el JSON crudo en
    pantalla completa es la peor forma de enterarse. Vuelve al panel con un
    aviso legible.

    El resto de los 403 con sesión válida (módulo no habilitado, CUIL ajeno,
    llamadas fetch/JS) sigue devolviendo JSON como siempre: ahí el JSON es
    la respuesta correcta, porque quien la lee es código."""
    if getattr(exc, "codigo", None) == "imagen" and _es_navegacion_de_pagina(request):
        destino = _panel_de(request.url.path)
        if destino and destino != "/ingresar-empresa":
            from urllib.parse import quote
            ancla = "#notificaciones" if request.url.path.startswith("/admin/notificacion") else ""
            return RedirectResponse(f"{destino}?error=imagen&aviso={quote(str(exc.detail))}{ancla}",
                                    status_code=303)
    if exc.status_code in (401, 403) and _es_navegacion_de_pagina(request):
        rol = _rol_de(request.url.path)
        destino = _panel_de(request.url.path)
        if destino and (not rol or not sesion_actual(request, rol)):
            return RedirectResponse(destino, status_code=303)
        # Sesión válida pero sin PERMISO de sección: al panel con un aviso.
        # Se distingue por el código y no por el status, porque un 403 puede
        # venir de otras cosas (módulo no habilitado, CUIL ajeno) donde el
        # JSON es la respuesta correcta -- hay un test que lo fija.
        if destino and getattr(exc, "codigo", None) == "sinpermiso":
            return RedirectResponse(f"{destino}?err=sinpermiso", status_code=303)
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail,
                                 "codigo": getattr(exc, "codigo", None)})


@app.middleware("http")
async def sin_cache_en_paneles(request: Request, call_next):
    """Los paneles se arman en el servidor con datos de la base. Sin esto el
    navegador los cachea y, al volver a una pestaña después de dar de alta algo,
    se ve la versión vieja hasta forzar recarga. No toca /logo ni /static."""
    respuesta = await call_next(request)
    if respuesta.headers.get("content-type", "").startswith("text/html"):
        respuesta.headers["Cache-Control"] = "no-store, must-revalidate"
    elif request.url.path.startswith("/static/"):
        # Assets vendoreados (Chart.js, panel_v2/, marca.css, fuentes):
        # cache de una hora + sello ?v= en la URL para romperlo al deployar
        # -- mismo patrón que /logo/{id} (docs/DASHBOARD.md §5.8).
        respuesta.headers["Cache-Control"] = "public, max-age=3600"
    return respuesta


# Cabeceras de seguridad en TODA respuesta (XSK H-0007). Antes no se emitía
# ninguna. `nosniff` corta el MIME sniffing (agrava los uploads); frame-ancestors
# 'none' evita el clickjacking; Referrer-Policy no filtra la URL a terceros;
# HSTS solo en demo/prod (HTTPS). La CSP es PERMISIVA con inline a propósito:
# la app tiene mucho <script>/<style> en línea, así que 'unsafe-inline' es
# necesario hoy. Endurecerla (nonces por request) para que contenga de verdad
# el XSS de un SVG/HTML subido es un follow-up (ENT-01/ENT-02). Por eso H-0007
# queda PARCIAL: las cabeceras están, la CSP todavía no es estricta.
#
# `blob:` va en `img-src` y en `media-src` y NO se puede sacar: es lo que la
# app usa para MOSTRARLE a una persona el archivo que acaba de elegir, antes
# de subirlo. La foto de perfil del afiliado y la del empleador se achican en
# un <canvas> y para eso primero se cargan en un <img src="blob:...">; las
# miniaturas y los videos de Recursos se previsualizan igual. Sin `blob:` el
# navegador bloquea ese <img>, salta `onerror` y la pantalla dice "No se pudo
# leer la imagen" sin que el archivo haya llegado nunca al servidor -- así se
# rompió la carga de foto de perfil el 2026-09-20, al estrenar estas
# cabeceras. Un `blob:` no es una fuente externa: lo fabrica el mismo
# documento a partir de un archivo que la persona eligió, así que no abre
# ninguna puerta que `data:` no tuviera ya abierta.
def _armar_csp(captcha_activo=None) -> str:
    """Arma la CSP. Con el captcha apagado devuelve la política de siempre,
    byte por byte. Con Turnstile prendido suma `https://challenges.cloudflare.com`
    en `script-src` (el api.js del widget) y un `frame-src` (el widget vive en un
    iframe de Cloudflare).

    **Es la excepción explícita D7 de PLAN_REGISTRO.md a "nada externo"**: se
    carga un script y un marco de un tercero, solo en las pantallas de registro
    y recuperación (el parcial `_captcha.html`), y solo si hay claves. Se evalúa
    UNA vez al importar (`CSP`), igual que el global de Jinja `captcha_site_key`:
    así la política y el widget nunca quedan desparejos."""
    if captcha_activo is None:
        captcha_activo = captcha.habilitado()
    origen = " https://challenges.cloudflare.com" if captcha_activo else ""
    partes = ["default-src 'self'",
              "img-src 'self' data: blob: https:",
              "media-src 'self' data: blob:",
              "style-src 'self' 'unsafe-inline'",
              f"script-src 'self' 'unsafe-inline'{origen}",
              "connect-src 'self' https:"]
    if captcha_activo:
        partes.append("frame-src https://challenges.cloudflare.com")
    partes += ["frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'"]
    return "; ".join(partes)


CSP = _armar_csp(False)          # la de siempre: la llevan todas las pantallas
CSP_INGRESOS = _armar_csp()      # con Turnstile si hay claves: SOLO los ingresos
# Dónde se dibuja el captcha: los dos logins con su pestaña de registro y las
# pantallas de recuperación de clave. El resto de la app sigue con la CSP de
# siempre, aunque el captcha esté prendido (QA etapa 1, hallazgo 3).
RUTAS_CON_CAPTCHA = ("/ingresar", "/ingresar-empresa")


def _csp_para(path: str) -> str:
    return CSP_INGRESOS if any(path == r or path.startswith(r + "/") for r in RUTAS_CON_CAPTCHA) else CSP


# Las sondas de salud no se filtran: Render las manda con el Host interno.
_RUTAS_SIN_FILTRO_DE_HOST = ("/healthz", "/readyz")


def _ruta_y_consulta(request: Request) -> str:
    """La ruta y la consulta del pedido tal como llegaron, para reenviarlo a
    otro origen sin cambiarle nada (el 308 conserva además método y cuerpo)."""
    cruda = request.scope.get("raw_path")
    ruta = cruda.decode("latin-1").split("?", 1)[0] if cruda else quote(request.url.path)
    consulta = request.url.query
    return ruta + ("?" + consulta if consulta else "")


@app.middleware("http")
async def solo_hosts_permitidos(request: Request, call_next):
    if request.url.path not in _RUTAS_SIN_FILTRO_DE_HOST and not entorno.host_permitido(request.headers.get("host")):
        return PlainTextResponse("Dominio no permitido", status_code=400)
    if request.url.path not in _RUTAS_SIN_FILTRO_DE_HOST:
        destino = entorno.reenvio_de_host(request.headers.get("host"))
        if destino:
            return RedirectResponse(destino + _ruta_y_consulta(request), status_code=308)
    return await call_next(request)


@app.middleware("http")
async def cabeceras_de_seguridad(request: Request, call_next):
    respuesta = await call_next(request)
    respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
    respuesta.headers.setdefault("X-Frame-Options", "DENY")
    respuesta.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    respuesta.headers.setdefault("Content-Security-Policy", _csp_para(request.url.path))
    if COOKIE_SECURE:      # entornos servidos por HTTPS
        respuesta.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return respuesta


@app.middleware("http")
async def renovar_sesion_por_actividad(request: Request, call_next):
    """Sesión de 15 minutos SIN uso (no un límite fijo desde el login): cada
    request autenticado reemite el token con la marca de tiempo actual y
    corre la cookie de expiración. Un usuario activo nunca se desloguea solo;
    uno inactivo 15 minutos sí. Si el token ya venció, no se toca -- sigue
    inválido y la ruta redirige a login como siempre.

    OJO: si la propia ruta (login/logout/elegir sindicato) ya puso un
    Set-Cookie para este nombre, hay que respetarlo tal cual y NO pisarlo
    con el valor que traía el request -- si no, un login nunca "prendería"
    de verdad: esta renovación reemitiría la sesión VIEJA por encima.

    Recorre las CUATRO cookies de rol (ver COOKIES_POR_ROL): un mismo
    request puede traer más de una sesión válida a la vez (ej. una pestaña
    de trabajador manda igual la cookie de sindicato si esa sesión sigue
    viva en el navegador) -- se renuevan todas las que estén presentes y
    vigentes, no solo la del rol que esa ruta puntual necesita.

    OJO: las cookies "extra" (identidad + sindicato elegido, no la sesión
    en sí) se renuevan en un tuple aparte, NO salen gratis de
    COOKIES_POR_ROL -- si se agrega un rol nuevo con sus propias cookies
    de identidad, hay que sumarlas ahí a mano o esa sesión pierde su
    identidad/sindicato elegido a los 15 minutos aunque el rol siga vigente."""
    respuesta = await call_next(request)

    def _ya_seteada(nombre: str) -> bool:
        prefijo = f"{nombre}=".encode()
        return any(k == b"set-cookie" and v.startswith(prefijo) for k, v in respuesta.raw_headers)

    hubo_sesion_valida = False
    for rol, nombre_cookie in COOKIES_POR_ROL.items():
        token = request.cookies.get(nombre_cookie, "")
        payload = auth.leer_sesion(token) if token else None
        if payload and payload.get("rol") == rol:
            hubo_sesion_valida = True
            if not _ya_seteada(nombre_cookie):
                nuevo = auth.crear_sesion(rol, payload.get("uid", 0), payload.get("sid", 0), ident=payload.get("ident", ""))
                set_cookie_segura(respuesta, nombre_cookie, nuevo)
    if hubo_sesion_valida:
        for cookie_extra in ("cuil_trab", "sind_elegido", "cuit_emp", "sind_elegido_emp"):
            valor = request.cookies.get(cookie_extra)
            if valor and not _ya_seteada(cookie_extra):
                set_cookie_segura(respuesta, cookie_extra, valor)
    return respuesta


# ---------- Salud del servicio (Health Check de Render) ----------
# Dos preguntas distintas con dos rutas distintas:
#
# - /healthz: "¿el proceso está vivo?". NO toca la base y es `async def`: corre
#   en el event loop y no en el threadpool, así responde aunque los 40 hilos
#   estén ocupados o el pool de conexiones agotado. Es la que va en el Health
#   Check Path de Render. Si apuntara a algo que usa la base, una base lenta
#   haría que Render reinicie el web service, que no arregla nada y encima
#   corta a todos los que sí estaban siendo atendidos.
# - /readyz: "¿puedo atender pedidos ahora?". Hace un SELECT 1 con techo de 2 s.
#   Para mirar a mano o desde un monitor externo, no para que Render reinicie.
#
# Ninguna de las dos pide sesión ni revela datos: solo dicen si están bien.
_SONDA_BASE = ThreadPoolExecutor(max_workers=2, thread_name_prefix="readyz")
READYZ_TECHO_SEGUNDOS = 2.0


def _ping_a_la_base() -> None:
    with db.engine.connect() as conexion:
        conexion.execute(db.text("SELECT 1"))


@app.get("/healthz")
async def healthz():
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


@app.get("/readyz")
async def readyz():
    sin_cache = {"Cache-Control": "no-store"}
    try:
        await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(_SONDA_BASE, _ping_a_la_base),
            timeout=READYZ_TECHO_SEGUNDOS)
    except asyncio.TimeoutError:
        return JSONResponse({"ok": False, "motivo": f"la base no respondió en {READYZ_TECHO_SEGUNDOS:g} s"},
                            status_code=503, headers=sin_cache)
    except Exception as e:
        print(f"[readyz] la base no está lista: {type(e).__name__}")
        return JSONResponse({"ok": False, "motivo": "la base no está lista"},
                            status_code=503, headers=sin_cache)
    return JSONResponse({"ok": True}, headers=sin_cache)


@app.get("/logo/{sindicato_id}")
def servir_logo(sindicato_id: int, tono: str = ""):
    """Sirve el logo de un sindicato guardado en la base (Opción B).

    `?tono=oscuro` lo devuelve como silueta del color más oscuro de la marca
    (para fondos claros: burbujas del mapa, encabezados claros) y
    `?tono=claro` como silueta blanca. Se derivan del mismo archivo, sin
    guardar nada más; si no se puede sacar la silueta sale el logo original."""
    with db.get_session() as s:
        sind = s.get(Sindicato, sindicato_id)
        if not sind or not sind.logo_datos:
            raise HTTPException(404, "Sin logo")
        # Sin el margen vacío que traiga el archivo (logos.py): si no, un logo
        # con mucho aire se ve diminuto en su caja.
        if tono in ("oscuro", "claro"):
            color = "#ffffff" if tono == "claro" else logos.color_mas_oscuro(
                [sind.color_base, sind.color_primario, sind.color_acento, sind.color_secundario])
            datos, mime = logos.monocromo_recortado(("sindicato", sindicato_id), sind.logo_datos,
                                                    sind.logo_mime, color)
        else:
            datos, mime = logos.recortado(("sindicato", sindicato_id), sind.logo_datos, sind.logo_mime)
        return BinResponse(
            content=datos,
            media_type=mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )


def _url_foto_portada(sindicato_id, tema: str) -> dict | None:
    """La foto de portada del modelo para una pantalla: {"url", "foco_x",
    "foco_y", "descripcion", "url_color", "saturacion"}, o None si la
    biblioteca de ese modelo todavía no tiene ninguna para este sindicato
    (la portada se arma sin foto). `saturacion` es cuánto color eligió el
    sindicato (0 a 100); si la foto no tiene versión en color vale 0 y
    `url_color` es None, así la plantilla no pide una imagen que no existe."""
    f = db.foto_portada_de(sindicato_id, tema) if sindicato_id else None
    if not f:
        return None
    saturacion = db.saturacion_foto_de(sindicato_id, tema) if f["color"] else 0
    return {"url": f"/foto-tema/{f['id']}?v={f['v']}", "foco_x": f["foco_x"],
            "foco_y": f["foco_y"], "descripcion": f["descripcion"],
            "url_color": f"/foto-tema/{f['id']}/color?v={f['v_color']}" if f["color"] else None,
            "saturacion": saturacion}


def _foto_tema_visible(f, request: Request) -> bool:
    """¿Se le sirve esta foto a quien la pide? Las publicadas de la biblioteca
    global y TODAS las propias de un sindicato son decorado de la app y se
    sirven a cualquiera, como el logo (el aislamiento está en los listados y
    en elegir/editar/borrar, no en la imagen); un borrador de la biblioteca
    global solo lo ve plataforma."""
    if not f:
        return False
    return f.sindicato_id is not None or f.publicada or bool(sesion_actual(request, "plataforma"))


@app.get("/foto-tema/{foto_id}")
def servir_foto_tema(foto_id: int, request: Request):
    """Una foto de la biblioteca de un modelo (PLAN_TEMAS.md, D5), global o
    propia de un sindicato (`_foto_tema_visible`)."""
    f = db.foto_tema(foto_id)
    if not _foto_tema_visible(f, request):
        raise HTTPException(404, "Sin foto")
    return BinResponse(content=f.datos, media_type=f.mime or "image/webp",
                       headers={"Cache-Control": "public, max-age=3600"})


@app.get("/foto-tema/{foto_id}/color")
def servir_foto_tema_color(foto_id: int, request: Request):
    """La misma foto, en su versión original a color (2026-10-29). Misma
    puerta que la normalizada; 404 si la foto se subió antes y no la tiene."""
    f = db.foto_tema(foto_id)
    if not _foto_tema_visible(f, request):
        raise HTTPException(404, "Sin foto")
    if not f.datos_color:
        raise HTTPException(404, "Esta foto no tiene versión en color")
    return BinResponse(content=f.datos_color, media_type=f.mime_color or "image/webp",
                       headers={"Cache-Control": "public, max-age=3600"})


@app.get("/firma/{sindicato_id}")
def servir_firma(sindicato_id: int):
    """Firma digitalizada de la autoridad, para la credencial del trabajador."""
    with db.get_session() as s:
        sind = s.get(Sindicato, sindicato_id)
        if not sind or not sind.firma_datos:
            raise HTTPException(404, "Sin firma")
        return BinResponse(
            content=sind.firma_datos,
            media_type=sind.firma_mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )


@app.get("/noticia-imagen/{noticia_id}/{n}")
def servir_imagen_noticia(noticia_id: int, n: int):
    """Sirve la imagen 1 o 2 de una noticia, guardada en la base (mismo
    patrón que el logo del sindicato)."""
    if n not in (1, 2):
        raise HTTPException(404, "Imagen inválida")
    with db.get_session() as s:
        noticia = s.get(Noticia, noticia_id)
        datos = (noticia.imagen1_datos if n == 1 else noticia.imagen2_datos) if noticia else None
        mime = (noticia.imagen1_mime if n == 1 else noticia.imagen2_mime) if noticia else ""
        if not noticia or not datos:
            raise HTTPException(404, "Sin imagen")
        return BinResponse(
            content=datos, media_type=mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )


@app.get("/noticia-imagen/{noticia_id}/{n}/normalizada")
def servir_imagen_noticia_normalizada(noticia_id: int, n: int):
    """La misma imagen en su versión normalizada (gris, niveles y brillo
    parejos), para que la portada funda la de color encima según el nivel
    que eligió el sindicato (2026-10-29). Una noticia de antes la calcula
    la primera vez que se pide."""
    if n not in (1, 2):
        raise HTTPException(404, "Imagen inválida")
    datos, mime = db.imagen_normalizada(Noticia, noticia_id, f"imagen{n}")
    if not datos:
        raise HTTPException(404, "Sin imagen")
    return BinResponse(content=datos, media_type=mime, headers={"Cache-Control": "public, max-age=3600"})


@app.get("/beneficio-imagen/{beneficio_id}/normalizada")
def servir_imagen_beneficio_normalizada(beneficio_id: int):
    """La imagen del beneficio normalizada (ver la de noticias)."""
    datos, mime = db.imagen_normalizada(Beneficio, beneficio_id, "imagen")
    if not datos:
        raise HTTPException(404, "Sin imagen")
    return BinResponse(content=datos, media_type=mime, headers={"Cache-Control": "public, max-age=3600"})


@app.get("/beneficio-imagen/{beneficio_id}")
def servir_imagen_beneficio(beneficio_id: int):
    """Sirve la imagen de un beneficio (una sola, es la que se expone en el
    carrusel), guardada en la base -- mismo patrón que el logo/noticias."""
    with db.get_session() as s:
        b = s.get(Beneficio, beneficio_id)
        if not b or not b.imagen_datos:
            raise HTTPException(404, "Sin imagen")
        return BinResponse(
            content=b.imagen_datos, media_type=b.imagen_mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )


@app.get("/logo-plataforma")
def servir_logo_plataforma():
    """Logo de la plataforma para FONDO CLARO (logins). Si no cargó
    ninguno, las templates caen al SVG estático de siempre (no se llama a
    esta ruta en ese caso)."""
    with db.get_session() as s:
        cfg = s.get(ConfiguracionPlataforma, 1)
        if not cfg or not cfg.logo_datos:
            raise HTTPException(404, "Sin logo")
        datos, mime = logos.recortado("plataforma", cfg.logo_datos, cfg.logo_mime)
        return BinResponse(
            content=datos,
            media_type=mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )


@app.get("/logo-plataforma-oscuro")
def servir_logo_plataforma_oscuro():
    """Logo de la plataforma para FONDO OSCURO (encabezados de admin/
    trabajador/empresa/plataforma). Las templates que lo piden ya resuelven
    el fallback al logo claro / SVG estático si este todavía no se cargó."""
    with db.get_session() as s:
        cfg = s.get(ConfiguracionPlataforma, 1)
        if not cfg or not cfg.logo_datos_oscuro:
            raise HTTPException(404, "Sin logo")
        datos, mime = logos.recortado("plataforma-oscuro", cfg.logo_datos_oscuro, cfg.logo_mime_oscuro)
        return BinResponse(
            content=datos,
            media_type=mime or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=3600"},
        )
templates = Jinja2Templates(directory="templates")
# Entorno (local/pruebas/demo/prod) disponible en TODAS las plantillas sin
# pasarlo en cada TemplateResponse: el distintivo de _entorno.html y la fila
# del "Acerca de" lo leen de acá. Ver entorno.py.
templates.env.globals["texto_tolerancia_alta"] = texto_tolerancia_alta
templates.env.globals["entorno"] = entorno.ENTORNO
templates.env.globals["distintivo_entorno"] = entorno.MUESTRA_DISTINTIVO


def _sello_static(nombre: str) -> str:
    """Sello de versión de un archivo de /static, para romper la caché.

    /static sale con Cache-Control de una hora. Sin sello, un cambio de CSS
    tarda hasta 60 minutos en llegarle a quien ya visitó la app: mientras
    tanto ve el HTML NUEVO con la hoja VIEJA, que es peor que ver la versión
    anterior entera. Pasó de verdad el 2026-09-03 con marca.css: las clases
    del modal de noticia no existían todavía en la hoja cacheada y el modal
    salió sin fondo y con las fotos a tamaño natural.

    El sello sale del archivo (mtime + tamaño), no de version.py: así cambia
    aunque alguien toque el CSS sin subir la versión, y en desarrollo se
    refresca sin reiniciar. El stat por request es despreciable.
    """
    try:
        st = (Path("static") / nombre).stat()
        return f"{int(st.st_mtime)}-{st.st_size}"
    except OSError:
        return ""


templates.env.globals["sello_static"] = _sello_static
# Los colores de marca corregidos para que se lean (PLAN_TEMAS.md, bloque 7):
# las plantillas los vuelcan como variables con templates/_paleta_legible.html.
templates.env.globals["paleta_legible"] = temas.paleta_legible
# Las reglas de la foto de portada (formato, tamaños, niveles de color) las
# lee de acá TODA pantalla que las nombre: ningún número va a mano en una
# plantilla (fotos_tema.py es el único lugar).
templates.env.globals["fotos_reglas"] = fotos_tema.reglas()


def _url_static(nombre: str) -> str:
    """La URL completa de un archivo de /static CON su sello (`?v=`). Es lo que
    usan las plantillas de la recuperación de clave (`url_static('...')`) y el
    mapa funcional: un solo lugar donde se arma, en vez de escribir la ruta y
    acordarse del sello a mano (QR-7)."""
    return f"/static/{nombre}?v={_sello_static(nombre)}"


templates.env.globals["url_static"] = _url_static
# Clave pública del widget de Turnstile; vacía = captcha apagado y el parcial
# `_captcha.html` no dibuja nada. Se lee al arrancar, igual que la CSP.
templates.env.globals["captcha_site_key"] = captcha.site_key()
# ¿Se dibuja «Continuar con Google»? Se evalúa al renderizar (las variables se
# leen en cada llamada, como en google_auth). El login del panel se renderiza
# desde varias rutas, por eso es un global y no una variable de contexto.
templates.env.globals["google_configurado"] = google_auth.configurado
# Las fechas que lee una persona van en dd/mm/aaaa, también en las
# plantillas: "2026-10-12" es el formato de la base, no el de la pantalla.
templates.env.filters["dia"] = fechas.dia_legible
templates.env.filters["periodo"] = fechas.periodo_legible
# Números del panel en formato argentino (auditoría de diseño G4-35): «$ 1,00»,
# «2,5%», «1.583», «sep. 2026», el CUIL con guiones. Solo al mostrar.
templates.env.filters["miles"] = formato_ar.miles
templates.env.filters["pesos"] = formato_ar.pesos
templates.env.filters["porcentaje"] = formato_ar.porcentaje
templates.env.filters["periodo_corto"] = formato_ar.periodo_corto
templates.env.filters["cuil"] = formato_ar.cuil
templates.env.globals["vigencia_texto"] = formato_ar.vigencia


@app.on_event("startup")
def _startup():
    db.init_db()
    # Las grillas salariales viven en la base (PLAN_CONVENIO_ESCALAS.md D8):
    # se siembran desde data/ si faltan y se le pasan a grilla_bancaria. Si la
    # tabla todavía no existe (el código llegó antes que la migración), la
    # calculadora sigue con los archivos: nunca tumba el arranque.
    try:
        _refrescar_grillas(forzar=True)
    except Exception as e:
        print(f"[grillas] no se cargaron de la base ({type(e).__name__}: {e})")
    # Las preguntas frecuentes del convenio, lo mismo (D41): archivo = semilla.
    try:
        _refrescar_preguntas(forzar=True)
    except Exception as e:
        print(f"[frecuentes] no se cargaron de la base ({type(e).__name__}: {e})")
    # El lector de fotos del enmascarado se carga al arrancar y no con la
    # primera foto del día. Nunca puede tumbar el arranque (mejor esfuerzo).
    if preparacion.modo() != "apagado":
        try:
            lectores.precargar()
            ocr = "listo" if lectores.ocr_disponible() else "no disponible (solo PDF digital)"
            print(f"[enmascarado] modo {preparacion.modo()}, OCR {ocr}")
        except Exception as e:
            print(f"[enmascarado] no se precargó el OCR ({type(e).__name__})")
    # Ninguna indexación de convenio sobrevive a un reinicio: corre en un
    # hilo de ESTE proceso. Lo que quedó en "procesando" está muerto y hay
    # que decirlo, o el admin ve un cartel que no avanza nunca.
    # try/except a propósito, y no por prolijidad: si el código nuevo llega a
    # Render ANTES de que corra `alembic upgrade head`, la tabla todavía no
    # existe y esta consulta tumba el arranque de TODA la app -- no solo de
    # esta feature. Verificado: sin las tablas, el startup revienta con
    # UndefinedTable y el servicio no levanta.
    # El arranque nunca puede depender de una migración que quizá no corrió.
    # El planificador de planes de Render: un hilo que aplica las reglas
    # programadas en la solapa "Planes". Solo en Pruebas, que es el único
    # entorno donde esa solapa existe.
    if entorno.ENTORNO == "pruebas":
        try:
            if planificador.arrancar():
                print("[planificador] hilo de planes programados en marcha")
        except Exception as e:
            print(f"[planificador] no arrancó ({type(e).__name__}: {e})")
        # Segunda vía del colector de métricas: respaldo de GitHub Actions, que se atrasa
        # (observabilidad/hilo_colector.py). Nunca puede tumbar el arranque.
        try:
            hilo_colector.arrancar(entorno.ENTORNO)
        except Exception as e:
            print(f"[colector-metricas] no arrancó ({type(e).__name__}: {e})")
        # El resumen del día por Telegram (resumen_diario.py). Nunca tumba el arranque.
        try:
            resumen_diario.arrancar(entorno.ENTORNO)
        except Exception as e:
            print(f"[resumen-diario] no arrancó ({type(e).__name__}: {e})")

    try:
        colgadas = db.rescatar_indexaciones_colgadas()
        if colgadas:
            print(f"[convenio] {colgadas} indexacion(es) interrumpida(s) marcadas como error")
    except Exception as e:
        print(f"[convenio] no se pudo revisar indexaciones colgadas ({type(e).__name__}). "
              f"Normal si la migración del convenio todavía no corrió.")


# ================= App del trabajador =================
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    # La raíz es la PUERTA: tres entradas, una por app. Hasta el 2026-09-26
    # servía trabajador.html sin sesión -- cualquiera que entrara a la URL
    # caía en "subí tu recibo" salteándose el login, y /api/leer le leía el
    # archivo con la IA (créditos pagos) sin saber quién era.
    return templates.TemplateResponse("inicio.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
    })


def _exigir_trabajador_logueado(request: Request) -> str:
    """Las rutas que mandan un documento a la IA exigen sesión de trabajador:
    sin ella no hay a quién atribuir la lectura ni contra qué CUIL cortar un
    documento ajeno, y el costo lo paga la plataforma."""
    cuil = _cuil_seguro(request)
    if not cuil:
        raise ErrorApp("E-SESION-02")
    return cuil


def _registrar_uso_fallido(e: BaseException, sindicato_id, cuil: str, tipo: str) -> None:
    """Una lectura que la API contestó pero que no se pudo interpretar (se
    cortó, o no volvió JSON) IGUAL se pagó. extractor.ErrorLectura se trae el
    `uso` adentro justamente para que esa llamada no desaparezca del panel de
    costos. Un error de red no trae uso y no registra nada: ahí no hubo
    respuesta que cobrar."""
    uso = getattr(e, "uso", None)
    if not uso:
        return
    db.registrar_uso_ia(sindicato_id, cuil, tipo, uso["modelo"], uso["tokens_entrada"],
                        uso["tokens_salida"], uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))


# ---------- Enmascarado antes de la IA (PLAN_ENMASCARADO.md) ----------
# Mejor esfuerzo (CLAUDE.md, decisión del 2026-09-24): nada de esto puede
# frenar ni demorar la lectura del recibo. Con ENMASCARADO=apagado (default)
# no se hace nada y las rutas quedan exactamente como antes.

def _conocidos_trabajador(cuil: str):
    """Lo que la app ya sabe de quien sube el documento: su CUIL, su nombre
    (la persona, CuentaTrabajador) y los CUITs de sus empleadores. Buscar un
    texto conocido es lo que más fiable hace el tapado, y es lo que permite
    rearmar un CUIT con certeza aunque el OCR le erre un dígito. None en modo
    apagado: no se toca la base."""
    if not cuil or preparacion.modo() == "apagado":
        return None
    try:
        nombre = (db.datos_personales(cuil) or {}).get("nombre") or ""
    except Exception:
        nombre = ""
    return preparacion.E.Conocidos(cuil=cuil, nombre=nombre, cuits=db.cuits_conocidos(cuil=cuil))


def _exigir_imagen_manejable(contenido: bytes, content_type: str) -> None:
    """Rechaza con 400 un archivo que no es una foto JPG, PNG o WEBP ni un PDF
    (E-IMAGEN-02, por su contenido, no por el tipo declarado) y, con E-IMAGEN-01,
    una imagen con más píxeles de los que el
    servidor puede abrir, mirando solo la cabecera: no se decodifica nada. Va
    ANTES de cualquier otro trabajo con el archivo, en el modo que sea (con el
    enmascarado apagado la imagen no se abre acá, pero la IA y el diagnóstico sí
    la miran). El OOM de Pruebas del 2026-11-06 fue una foto de celular; una
    imagen absurda no puede tumbar la instancia entera."""
    try:
        tipo = imagenes.tipo_de_documento(contenido)
    except imagenes.FormatoNoAdmitido:
        raise ErrorApp("E-IMAGEN-02")
    except imagenes.DecompressionBombError:
        raise ErrorApp("E-IMAGEN-01")
    try:
        # Se mira por lo que el archivo ES, no por lo que declaró el cliente.
        lectores.exigir_tamano_razonable(contenido, "application/pdf" if tipo == "pdf" else "image/")
    except lectores.ImagenDemasiadoGrande as e:
        raise ErrorApp("E-IMAGEN-01", f"(Mide {str(e).removeprefix('mide ')}.)")


# Cupo de lecturas simultáneas por proceso (2026-11-06). Abrir una foto, leerla con
# el OCR y tapar son ~30 MiB de pico por documento (medido, foto de 12 MP): dos o
# tres a la vez ya son 60 a 90 MiB sobre los ~155 MiB de margen que tenía Pruebas,
# y cinco la tumban. Con el cupo lleno el pedido ESPERA su turno (no se rechaza);
# solo si espera más de `LECTURA_ESPERA_S` se contesta 503 (E-SERVIDOR-04). Lo que
# se guarda mientras la IA contesta (segundos) es 2 MiB: no hace falta cupo ahí.
# Es un asyncio.Semaphore: esperar no ocupa ningún hilo del threadpool.
_CUPO_LECTURA: dict = {"loop": None, "n": 0, "sem": None}


def _lecturas_en_paralelo() -> int:
    try:
        return max(1, int(os.getenv("LECTURA_CUPO", "2").strip() or 2))
    except ValueError:
        return 2


def _espera_de_lectura() -> float:
    try:
        return max(0.0, float(os.getenv("LECTURA_ESPERA_S", "45").strip() or 45))
    except ValueError:
        return 45.0


def _cupo_de_lectura() -> asyncio.Semaphore:
    """El semáforo del proceso. Se rehace si cambia el cupo o el loop (en la app
    hay un solo loop; los tests de rutas con TestClient arman uno por pedido)."""
    loop, n = asyncio.get_running_loop(), _lecturas_en_paralelo()
    if _CUPO_LECTURA["loop"] is not loop or _CUPO_LECTURA["n"] != n:
        _CUPO_LECTURA.update(loop=loop, n=n, sem=asyncio.Semaphore(n))
    return _CUPO_LECTURA["sem"]


async def _preparar_con_cupo(contenido: bytes, content_type: str, conocidos):
    cupo = _cupo_de_lectura()
    try:
        await asyncio.wait_for(cupo.acquire(), timeout=_espera_de_lectura())
    except asyncio.TimeoutError:
        print(f"[E-SERVIDOR-04] lecturas en curso: {_lecturas_en_paralelo()}, sin lugar a tiempo")
        raise ErrorApp("E-SERVIDOR-04")
    try:
        return await run_in_threadpool(preparacion.preparar, contenido, content_type, conocidos)
    finally:
        cupo.release()


async def _preparar_para_ia(contenido: bytes, content_type: str, conocidos, sid, tipo: str):
    """Tapa lo que identifica (si el modo lo pide) y deja el registro. En un
    hilo aparte, como la llamada a la IA: el OCR usa CPU. Pasa por el cupo de
    lecturas simultáneas (`LECTURA_CUPO`)."""
    _exigir_imagen_manejable(contenido, content_type)
    if preparacion.modo() == "apagado":
        return preparacion.Preparado("apagado")
    try:
        prep = await _preparar_con_cupo(contenido, content_type, conocidos)
    except ErrorApp:
        raise
    except Exception:
        prep = preparacion.Preparado("apagado")
    rid = db.registrar_enmascarado(sid or None, tipo, prep.registro)
    await _guardar_diagnostico(rid, prep, contenido, content_type)
    return prep


async def _guardar_diagnostico(rid, prep, contenido: bytes, content_type: str) -> None:
    """TRANSITORIO, solo Pruebas: guarda la imagen original y la enviada a la
    IA para revisarlas desde /plataforma (preparacion.guardar_imagenes_habilitado).
    Nunca frena el recibo."""
    if not rid or not preparacion.guardar_imagenes_habilitado():
        return
    try:
        par = await run_in_threadpool(preparacion.imagenes_diagnostico, prep, contenido, content_type)
        if par:
            db.guardar_imagenes_enmascarado(rid, *par, dias=preparacion.DIAS_IMAGENES)
    except Exception as e:
        print(f"[enmascarado] diagnóstico sin guardar ({type(e).__name__})")


def _para_la_ia(prep) -> dict:
    """Los argumentos extra para extraer(): la imagen ya preparada (tapada o
    no) y el aviso de zonas tapadas. Vacío en modo apagado: la llamada queda
    idéntica a la de siempre."""
    if prep.imagen is None:
        return {}
    return {"imagen": prep.imagen, "aviso_enmascarado": prep.tapado}


def _acreditar_recibo_propio(cuil_sesion: str, recibo: dict) -> None:
    """Nivel 3 de fiabilidad (PLAN_REGISTRO.md, D3): "recibo propio verificado
    por la IA". Se otorga en `/api/leer`, DESPUÉS del corte de pertenencia
    (E-RECIBO-04), porque ahí la que leyó el documento fue la IA: el CUIL
    sale del archivo y no de un JSON que arma el cliente (`/api/validar`
    recibe el recibo del cliente y no acredita nada).

    Se exige el CUIL leído presente e igual al de la sesión FIRMADA: un recibo
    donde la IA no pudo leer el CUIL pasa el corte de pertenencia pero no
    acredita nada. `subir_nivel` solo sube, así que no baja un nivel 4. Sesión
    corta y propia (a esta altura de `/api/leer` no hay ninguna abierta).

    Con `MOCK_EXTRACTOR=1` (Pruebas) el mock devuelve el CUIL de la sesión y
    el nivel sube igual: no hay lectura real, pero es el entorno de pruebas."""
    cuil_sesion = _norm_cuil(cuil_sesion)
    cuil_leido = _norm_cuil((recibo.get("empleado") or {}).get("cuil"))
    if not cuil_sesion or not cuil_leido or cuil_leido != cuil_sesion:
        return
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(
            CuentaTrabajador.cuil == cuil_sesion)).first()
        if cuenta and db.subir_nivel(s, cuenta, "recibo_propio"):
            s.commit()


@app.post("/api/leer")
async def api_leer(request: Request, archivo: UploadFile = File(...)):
    _exigir_trabajador_logueado(request)
    contenido = await archivo.read()
    sid = sindicato_activo_trabajador(request)
    conocidos = _conocidos_trabajador(_cuil_seguro(request))
    prep = await _preparar_para_ia(contenido, archivo.content_type, conocidos, sid, "recibo")
    # Un recibo de OTRA persona se corta acá, ANTES de mandarlo a la IA: ni se
    # paga la lectura ni sale el documento. Solo con un CUIL ajeno de dígito
    # verificador válido (enmascarado.pertenece): un dígito mal leído por el OCR
    # no puede rechazarle a nadie su propio recibo. En sombra solo se anota.
    if prep.modo == "activo" and prep.pertenece is False:
        raise ErrorApp("E-RECIBO-04")
    try:
        # La llamada a la IA es sincrónica y puede tardar varios segundos --
        # se corre en un hilo aparte para no bloquear el worker de FastAPI
        # (y con él, a todos los demás pedidos) mientras se espera la respuesta.
        recibo, uso = await run_in_threadpool(extraer, contenido, archivo.content_type,
                                              db.modelo_ia("recibos"), **_para_la_ia(prep))
    except Exception as e:
        _registrar_uso_fallido(e, sid or None, _cuil_seguro(request), "recibo")
        raise ErrorApp("E-RECIBO-01")
    # Se registra apenas se llama a la IA -- el costo ya se generó, sea cual
    # sea el resultado (confianza baja, o si el trabajador nunca confirma).
    db.registrar_uso_ia(sid or None, _cuil_seguro(request), "recibo",
                         uso["modelo"], uso["tokens_entrada"], uso["tokens_salida"],
                         uso.get("duracion_ms", 0),
                         uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
    # El CUIL impreso con el verificador mal (SDN, 2026-11-04): se guarda lo que
    # dice el documento ANTES de rearmarlo (lo que leyó la IA y lo que leyó el
    # tapado), para que /api/validar avise. No frena: un CUIL inválido no es
    # de otra persona.
    impreso = cuil_impreso_invalido(
        [(recibo.get("empleado") or {}).get("cuil")]
        + ([k.texto for k in prep.analisis.cajas if k.tipo == "cuil"] if prep.analisis else []),
        _cuil_seguro(request))
    if prep.tapado:
        # Lo que se le tapó a la IA vuelve con lo leído acá (CUIL y CUIT del
        # documento; nombre de la persona). Antes de los chequeos de siempre,
        # que así siguen mirando el CUIL del recibo.
        preparacion.rearmar_recibo(recibo, prep.analisis, conocidos,
                                   lambda cuit: db.razon_social_de_cuit(sid, cuit))
    if impreso:
        recibo["cuil_impreso_invalido"] = impreso
    if recibo.get("confianza") == "baja":
        raise ErrorApp("E-RECIBO-02")
    # El recibo no es de quien inició sesión: cortar ACÁ, apenas se sabe.
    # El mismo chequeo está en /api/validar y ahí SIGUE (esa ruta se puede
    # llamar sola, con cualquier payload), pero para esto llegaba tarde: la
    # pantalla de confirmar ya le había mostrado a quien subió el archivo el
    # nombre, el CUIL, el empleador y todos los importes de OTRA persona.
    # Reportado por Sd el 2026-09-14 con un recibo ajeno leído entero.
    # El CUIL recién se conoce DESPUÉS de leer, así que la llamada a la IA ya
    # se hizo y ya quedó registrada arriba (el costo es real); lo que no pasa
    # de acá es el contenido. Va antes de guardar el recibo sospechoso a
    # propósito: de un recibo ajeno no se guarda nada, ni el archivo.
    if cuil_no_coincide(recibo, _cuil_seguro(request)):
        raise ErrorApp("E-RECIBO-04")
    _acreditar_recibo_propio(_cuil_seguro(request), recibo)
    # Alerta de posible adulteración (totales, CUIL, CUIT del empleador o
    # fechas): no bloquea el proceso, solo avisa y guarda una copia del
    # archivo original para que la plataforma la pueda revisar.
    alerta = recibo.get("alerta_adulteracion") or {}
    if alerta.get("detectada"):
        db.registrar_recibo_sospechoso(
            sid or None, _cuil_seguro(request), recibo.get("periodo") or "",
            alerta.get("motivo") or "", contenido, archivo.content_type, archivo.filename or "",
        )
    cuit_empleador = _norm_cuil((recibo.get("empleador") or {}).get("cuit"))
    nuevos = detectar_nuevos(db.conceptos_como_dicts(sid), recibo["lineas"], cuit_empleador)
    return {
        "recibo": recibo, "conceptos_nuevos": nuevos,
        # Los totales de la pantalla de confirmar los suma el servidor con la
        # misma regla de zonas que la validación (reintegros incluidos).
        "totales_leidos": totales_leidos(recibo),
        "advertencia_deposito": advertencia_ultimo_deposito(recibo),
        "alerta_adulteracion": alerta if alerta.get("detectada") else None,
    }


@app.post("/api/validar")
def api_validar(request: Request, payload: dict):
    recibo = payload["recibo"]
    nuevos = payload.get("conceptos_nuevos", [])
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise ErrorApp("E-SESION-01")

    cuil_sesion = _cuil_seguro(request)

    # Si el recibo no es de quien inició sesión, cortar ACÁ: no se cargan
    # conceptos nuevos al catálogo, no se valida nada, y no queda en el
    # historial — es como si no se hubiera subido nada.
    if cuil_no_coincide(recibo, cuil_sesion):
        return validar([], [], recibo, cuil_sesion=cuil_sesion)

    # Alta de conceptos nuevos como pendientes, EN EL SINDICATO del trabajador.
    # Se taguean con el CUIT del empleador de ESTE recibo (si se pudo leer):
    # así el código crudo de cada empleador no compite por el mismo casillero
    # que el de otro que use ese mismo código para algo distinto.
    if nuevos and sid:
        cuit_empleador = _norm_cuil((recibo.get("empleador") or {}).get("cuit"))
        with db.get_session() as s:
            catalogo_actual = s.exec(select(Concepto).where(Concepto.sindicato_id == sid)).all()
            existentes = {(c.codigo, c.cuit_empleador or "") for c in catalogo_actual}
            # Códigos genéricos ya cargados: si la IA identificó un aporte de
            # ley (jubilación/PAMI/obra social) en esta línea, y el sindicato
            # YA tiene el genérico correspondiente, se vincula automáticamente
            # (codigo_generico) al darlo de alta — así no queda un concepto
            # "huérfano" bajo el código crudo del empleador, sin conectar con
            # la fórmula del genérico (bug real encontrado con un recibo de
            # AFIP: el concepto quedaba creado pero la fórmula de JUBILACION
            # nunca lo encontraba).
            # Para la cuota vale también el genérico marcado como cuota de
            # afiliación aunque no se llame CUOTA_SINDICAL (validador.
            # generico_de_categoria): sin eso, la cuota de cada banco nuevo de
            # La Bancaria nacía sin vincular a su regla.
            genericos_dicts = [{"codigo": c.codigo, "cuit_empleador": c.cuit_empleador,
                                "categoria_sindical": c.categoria_sindical}
                               for c in catalogo_actual if not c.cuit_empleador]
            for n in nuevos:
                clave = (n["codigo"], cuit_empleador or "")
                if clave not in existentes:
                    generico = generico_de_categoria(n.get("categoria_universal"), genericos_dicts)
                    codigo_generico = (
                        generico["codigo"]
                        if generico and generico["codigo"] != n["codigo"]
                        else None
                    )
                    s.add(Concepto(
                        sindicato_id=sid,
                        codigo=n["codigo"], nombre=n["descripcion"], tipo=n["tipo"],
                        remunerativo=n.get("remunerativo", n.get("tipo") == "ingreso"),
                        alias=[n["descripcion"]], pendiente_revision=True,
                        cuit_empleador=cuit_empleador or None,
                        codigo_generico=codigo_generico,
                    ))
                    existentes.add(clave)
            s.commit()

    # Validar SOLO con conceptos y fórmulas de ESE sindicato. cuil_sesion viene
    # de la cookie (identidad real), no de lo que haya leído la IA del recibo.
    resultado = validar(db.conceptos_como_dicts(sid), db.formulas_como_dicts(sid), recibo,
                         tope_sindical_pct=db.obtener_tope_sindical(),
                         cuil_sesion=cuil_sesion, topes=db.topes_como_dicts())

    # Historial privado del trabajador: se registra CADA verificación, esté todo
    # en orden o no.
    with db.get_session() as s:
        registro = ReciboVerificado(
            sindicato_id=sid, cuil=cuil_sesion or resultado.get("cuil", ""),
            periodo=resultado.get("periodo", ""),
            fecha=fechas.ahora().strftime("%d/%m/%Y %H:%M"),
            estado=resultado.get("estado", ""),
            detalle={"recibo": recibo, "resultado": resultado},
            # Columnas analíticas del Panel Sindical (docs/DASHBOARD.md):
            # lo mismo que ya viaja en `detalle`, pero consultable en SQL.
            **dashboard.campos_analiticos(recibo, resultado),
        )
        s.add(registro)
        # OJO: el nivel 3 (recibo propio) NO se otorga acá. Esta ruta recibe
        # el recibo del CLIENTE y se puede llamar sola con cualquier JSON: un
        # impostor que solo conoce el CUIL (público) lo escribiría en
        # `recibo.empleado.cuil` y subiría de nivel sin ningún documento. El
        # nivel 3 sube en `/api/leer`, que es donde la IA lee el archivo.
        s.commit()
        resultado["recibo_verificado_id"] = registro.id

    return resultado


@app.post("/api/reportar")
def api_reportar(request: Request, payload: dict):
    """payload = {"recibo": {...}, "resultado": {...}} — se guarda el recibo
    completo, no solo el resultado, para que el sindicato pueda ver los
    conceptos igual que los ve el trabajador en el preview.

    Un recibo reportado (con inconsistencias) prueba igual que hubo
    retención de cuota sindical, así que además del Reporte (para que el
    sindicato lo revise) se registra como EnvioSindicato -- el mismo padrón
    de afiliados cotizantes que ya arma /api/enviar-sindicato para los
    recibos sin discrepancias. No reemplaza al Reporte, se suma."""
    sid, cuil, resultado = _envio_del_afiliado(request, payload)
    fecha = fechas.ahora().strftime("%d/%m/%Y %H:%M")
    monto = (resultado.get("retencion_sindical") or {}).get("total", 0.0)
    with db.get_session() as s:
        registro = _recibo_propio(s, resultado, sid, cuil)
        s.add(Reporte(
            sindicato_id=sid, fecha=fecha,
            cuil=cuil, periodo=resultado.get("periodo", ""),
            estado="nuevo", detalle=payload,
        ))
        s.add(EnvioSindicato(
            sindicato_id=sid, cuil=cuil,
            periodo=resultado.get("periodo", ""), monto_cuota=monto,
            fecha=fecha, detalle=payload,
        ))
        if registro:
            registro.enviado_sindicato = True
            registro.fecha_envio = fecha
            s.add(registro)
        s.commit()
    return {"ok": True}


@app.post("/api/enviar-sindicato")
def api_enviar_sindicato(request: Request, payload: dict):
    """Envío voluntario y explícito del trabajador: comparte los datos de su
    recibo (incluida la retención de cuota sindical) con su sindicato, para que
    lo use como prueba de afiliado cotizante (art. 21 bis, Dto 407/2026).
    payload = {"recibo": {...}, "resultado": {...}} (lo mismo que se guarda en
    el historial propio del trabajador — ver ReciboVerificado). "resultado"
    trae "recibo_verificado_id" del intento EXACTO que se está enviando."""
    sid, cuil, resultado = _envio_del_afiliado(request, payload)
    monto = (resultado.get("retencion_sindical") or {}).get("total", 0.0)
    fecha = fechas.ahora().strftime("%d/%m/%Y %H:%M")
    with db.get_session() as s:
        registro = _recibo_propio(s, resultado, sid, cuil)
        s.add(EnvioSindicato(
            sindicato_id=sid, cuil=cuil,
            periodo=resultado.get("periodo", ""), monto_cuota=monto,
            fecha=fecha, detalle=payload,
        ))
        if registro:
            registro.enviado_sindicato = True
            registro.fecha_envio = fecha
            s.add(registro)
        s.commit()
    return {"ok": True}


def _envio_del_afiliado(request: Request, payload: dict):
    """Lo común a /api/reportar y /api/enviar-sindicato (XSK H-0021): de quién
    es el envío lo dice la SESIÓN FIRMADA, nunca el cuerpo del pedido. Antes
    las dos rutas guardaban el CUIL que mandaba el navegador, así que un
    afiliado podía fabricar la prueba de "afiliado cotizante" (art. 21 bis) a
    nombre de otro. Si el cuerpo trae un CUIL -- el del resultado o el del
    recibo -- y no es el de la sesión, se corta con E-RECIBO-04 sin escribir
    nada, igual que /api/validar. Devuelve (sindicato, cuil, resultado)."""
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise ErrorApp("E-SESION-01")
    cuil = _cuil_seguro(request)
    if not cuil:
        raise ErrorApp("E-SESION-02")
    resultado = payload.get("resultado") or {}
    if (cuiles_distintos(resultado.get("cuil"), cuil)
            or cuil_no_coincide(payload.get("recibo") or {}, cuil)):
        raise ErrorApp("E-RECIBO-04")
    return sid, _norm_cuil(cuil), resultado


def _recibo_propio(s, resultado: dict, sid: int, cuil: str):
    """El ReciboVerificado que el envío dice mandar, solo si es DE ESTA
    PERSONA y de este sindicato (XSK H-0021). Antes alcanzaba con que fuera
    del sindicato: con un id ajeno (son consecutivos) un afiliado marcaba como
    enviado el recibo de otro, y desde ahí Reportes y el Panel mostraban su
    nombre, CUIL y empresa sin que lo hubiera consentido. Un id que no es
    suyo corta con E-RECIBO-04 antes de escribir nada; sin id, None."""
    recibo_id = resultado.get("recibo_verificado_id")
    if not recibo_id:
        return None
    try:
        registro = s.get(ReciboVerificado, int(recibo_id))
    except (TypeError, ValueError):
        registro = None
    if (not registro or registro.sindicato_id != sid
            or _norm_cuil(registro.cuil) != _norm_cuil(cuil)):
        raise ErrorApp("E-RECIBO-04")
    return registro


@app.get("/api/mis-recibos")
def api_mis_recibos(request: Request):
    """Historial privado del trabajador: todos los recibos que verificó,
    estén enviados a su sindicato o no."""
    cuil = _cuil_seguro(request)
    if not cuil:
        raise ErrorApp("E-SESION-02")
    with db.get_session() as s:
        recibos = s.exec(select(ReciboVerificado).where(ReciboVerificado.cuil == cuil)
                         .order_by(ReciboVerificado.id.desc())).all()
        nombres = {sind.id: sind.nombre for sind in s.exec(select(Sindicato)).all()}
    return [{
        "id": r.id, "sindicato": nombres.get(r.sindicato_id, ""),
        "periodo": r.periodo, "fecha": r.fecha, "estado": r.estado,
        "enviado": r.enviado_sindicato, "fecha_envio": r.fecha_envio,
        "detalle": r.detalle,
    } for r in recibos]


@app.post("/api/aportes")
async def api_aportes(request: Request, archivo: UploadFile = File(...)):
    """Lee el comprobante de aportes de ARCA que sube el trabajador y arma el
    semáforo. Lo persiste (si hay sesión de trabajador con sindicato
    resuelto) para que no se pierda al navegar o recargar la página."""
    cuil = _exigir_trabajador_logueado(request)
    contenido = await archivo.read()
    sid = sindicato_activo_trabajador(request)
    conocidos = _conocidos_trabajador(cuil)
    prep = await _preparar_para_ia(contenido, archivo.content_type, conocidos, sid, "aportes")
    if prep.modo == "activo" and prep.pertenece is False:
        raise ErrorApp("E-APORTE-03")
    try:
        datos, uso = await run_in_threadpool(extraer_aportes, contenido, archivo.content_type,
                                             db.modelo_ia("recibos"), **_para_la_ia(prep))
    except Exception as e:
        _registrar_uso_fallido(e, sid or None, cuil, "aportes")
        raise ErrorApp("E-APORTE-01")
    db.registrar_uso_ia(sid or None, cuil, "aportes",
                         uso["modelo"], uso["tokens_entrada"], uso["tokens_salida"],
                         uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
    if prep.tapado:
        preparacion.rearmar_aportes(datos, prep.analisis, conocidos)
    if datos.get("confianza") == "baja" or not datos.get("meses"):
        raise ErrorApp("E-APORTE-02")
    # Mismo corte que en /api/leer, y acá importa todavía más: sin este
    # chequeo, el comprobante de OTRA persona no solo se mostraba -- se
    # guardaba como semáforo propio (guardar_semaforo indexa por el CUIL de la
    # sesión, no por el del comprobante), y quedaba ahí al volver a entrar.
    if cuiles_distintos(datos.get("cuil"), cuil):
        raise ErrorApp("E-APORTE-03")
    resultado = calcular_semaforo(datos)
    if cuil and sid:
        db.guardar_semaforo(cuil, sid, resultado)
    return resultado


@app.get("/api/noticia/{noticia_id}")
def api_noticia(noticia_id: int, request: Request):
    """Detalle completo de una noticia (texto completo + flags de imagen)
    para el overlay de la portada/pestaña Novedades. Aísla por sindicato: no
    devuelve una noticia de un sindicato ajeno al del trabajador logueado."""
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No pudimos determinar tu sindicato. Volvé a ingresar.")
    n = db.noticia_por_id(noticia_id)
    if not n or n["sindicato_id"] != sid:
        raise HTTPException(404, "Noticia no encontrada")
    return {
        "id": n["id"], "titulo": n["titulo"], "bajada": n["bajada"],
        "texto_completo_html": _texto_con_links(n["texto_completo"]),
        "antiguedad": _antiguedad(n["creada"]),
        "tiene_imagen1": n["tiene_imagen1"], "tiene_imagen2": n["tiene_imagen2"],
        # solo si el formulario sigue activo: decide si se muestra el ícono
        "formulario_id": db.formulario_activo_de(sid, n["formulario_id"]),
    }


@app.get("/api/beneficio/{beneficio_id}")
def api_beneficio(beneficio_id: int, request: Request):
    """Detalle completo de un beneficio para el overlay del carrusel de la
    portada. Aísla por sindicato, igual que api_noticia."""
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No pudimos determinar tu sindicato. Volvé a ingresar.")
    b = db.beneficio_por_id(beneficio_id)
    if not b or b["sindicato_id"] != sid:
        raise HTTPException(404, "Beneficio no encontrado")
    return {
        "id": b["id"], "rubro": b["rubro"],
        "descripcion_html": _texto_con_links(b["descripcion"]),
        "link": b["link"], "tiene_imagen": b["tiene_imagen"],
        "formulario_id": db.formulario_activo_de(sid, b["formulario_id"]),
    }


# ================= Panel del sindicato =================
# Qué sección del panel exige cada ruta de /admin (ver permisos.py). El
# chequeo vive DENTRO de exigir_sindicato(), que todas estas rutas ya
# llamaban desde antes -- resuelve la sección mirando la ruta que FastAPI
# acaba de matchear. Un solo lugar que gatea, en vez de 73 lugares donde
# olvidarse. Y si una ruta nueva no se agrega acá, el acceso se RECHAZA en
# vez de quedar abierta (falla cerrado); test_areas_rutas.py recorre
# app.routes y avisa antes de que eso llegue a producción.
PERMISOS_RUTAS = {
    "/admin/trabajador":                    "trabajadores",
    "/admin/trabajador/generar-credencial": "trabajadores",
    "/admin/trabajador/masivo":             "trabajadores",
    "/admin/trabajador/georreferenciar-pendientes": "trabajadores",
    "/admin/trabajador/baja":               "trabajadores",
    "/admin/trabajador/alta-logica":        "trabajadores",
    "/admin/trabajador/confirmar-identidad": "trabajadores",
    "/admin/trabajador/restablecer-clave":  "trabajadores",
    "/admin/trabajadores/lista":            "trabajadores",
    "/admin/trabajador/delegado":           "trabajadores",

    # Afiliación en línea por delegado (PLAN_AFILIACION_ONLINE.md, A19): la
    # bandeja es de la sección «afiliaciones»; la configuración, además, solo la
    # toca el Super Admin (el handler lo exige).
    "/admin/afiliaciones/lista":            "afiliaciones",
    "/admin/afiliaciones/configuracion":    "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}":   "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}/imagen/{tipo}": "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}/firma": "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}/aceptar": "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}/rechazar": "afiliaciones",
    "/admin/afiliaciones/{solicitud_id}/reenviar": "afiliaciones",

    # La gestión de usuarios es del Super Admin y de nadie más: no es una
    # sección asignable (ver SECCION_SUPER_ADMIN en permisos.py).
    "/admin/usuario":                       SECCION_SUPER_ADMIN,
    "/admin/usuario/padron":                SECCION_SUPER_ADMIN,
    "/admin/usuario/editar":                SECCION_SUPER_ADMIN,
    "/admin/usuario/baja":                  SECCION_SUPER_ADMIN,
    "/admin/usuario/alta-logica":           SECCION_SUPER_ADMIN,
    "/admin/usuario/restablecer-clave":     SECCION_SUPER_ADMIN,
    "/admin/area":                          SECCION_SUPER_ADMIN,
    "/admin/area/estado":                   SECCION_SUPER_ADMIN,
    # Apariencia del sindicato (PLAN_TEMAS.md, bloque 3): pasa la puerta de
    # los administradores y el handler deja solo al general
    # (_exigir_super_admin). Es identidad del gremio entero, no de una
    # seccional: un admin local no la cambia para todos.
    "/admin/apariencia":                    SECCION_SUPER_ADMIN,
    "/admin/apariencia/tu-dia":             SECCION_SUPER_ADMIN,
    # Las fotos propias del sindicato (2026-11-06): se suben, se editan y se
    # borran desde Apariencia, y las rutas de datos exigen Super Admin igual.
    "/admin/apariencia/fotos":              SECCION_SUPER_ADMIN,
    "/admin/apariencia/fotos/{foto_id}":    SECCION_SUPER_ADMIN,
    "/admin/apariencia/fotos/{foto_id}/archivo": SECCION_SUPER_ADMIN,
    "/admin/apariencia/fotos/{foto_id}/borrar": SECCION_SUPER_ADMIN,

    "/admin/concepto":                      "conceptos",
    "/admin/concepto/borrar":               "conceptos",
    "/admin/concepto/confirmar":            "conceptos",
    "/admin/concepto/fusionar":             "conceptos",
    "/admin/conceptos-universales":         "conceptos",
    "/admin/reportes/lista":                "reportes",
    "/admin/reportes/recibo/{recibo_id}":   "reportes",
    "/admin/formula":                       "formulas",
    "/admin/formula/borrar":                "formulas",
    "/admin/aprender":                      "aprendizaje",
    "/admin/aprender/aplicar":              "aprendizaje",

    "/admin/noticia":                       "noticias",
    "/admin/noticia/borrar":                "noticias",
    "/admin/beneficio":                     "beneficios",
    "/admin/beneficio/borrar":              "beneficios",
    "/admin/listas":                        "listas",
    "/admin/lista/cargar":                  "listas",
    "/admin/lista/borrar":                  "listas",
    "/admin/listas/modelo/{plantilla}.csv": "listas",
    "/admin/lista/{lista_id}":              "listas",
    "/admin/lista/{lista_id}/datos.csv":    "listas",
    "/admin/seccional":                     "seccionales",
    "/admin/seccional/borrar":              "seccionales",
    "/admin/seccional/{seccional_id}/ficha": "seccionales",
    "/admin/seccionales/geocodificar":      "seccionales",
    "/admin/seccionales/localidades":       "seccionales",

    "/admin/notificacion":                  "notificaciones",
    "/admin/notificacion/preview":          "notificaciones",
    "/admin/notificacion/{notificacion_id}/destinatarios": "notificaciones",

    # Responder un trámite y diseñar el formulario son permisos distintos:
    # quien edita el formulario elige el área receptora.
    "/admin/encuesta":                      "encuestas",
    "/admin/encuesta/disclaimer":           "encuestas",
    "/admin/encuesta/notificar":            "encuestas",
    "/admin/encuesta/noticia":              "encuestas",
    "/admin/encuesta/avisos":               "encuestas",
    "/admin/encuesta/publicar":             "encuestas",
    "/admin/encuesta/cerrar":               "encuestas",
    "/admin/encuesta/destinatarios":        "encuestas",
    "/admin/encuesta/borrar":               "encuestas",
    "/admin/encuesta/duplicar":             "encuestas",
    # Leer los resultados es otra sección que armarlos (N17): un delegado
    # puede mirar el dashboard sin poder lanzar nada.
    "/admin/encuesta/{encuesta_id}/resultados":  "encuestas_resultados",
    "/admin/encuesta/resultados":                "encuestas_resultados",
    "/admin/encuesta/evolucion":                 "encuestas_resultados",
    "/admin/encuesta/cruce":                     "encuestas_resultados",
    "/admin/encuesta/exportar":                  "encuestas_resultados",

    "/admin/tramite-tipo":                  "tramites_formularios",
    "/admin/tramite-tipo/probar":           "tramites_formularios",
    "/admin/tramite-tipo/nombres":          "tramites_formularios",
    "/admin/tramite-tipo/borrar":           "tramites_formularios",
    "/admin/tramite/{tramite_id}":          "tramites_recibidos",
    "/admin/tramite/{tramite_id}/nota":     "tramites_recibidos",
    # Derivar es parte de atender el trámite, no de diseñar el formulario:
    # va con "recibidos". Quién puede hacerlo de verdad lo decide además
    # _exigir_responder_tramite (solo el área que lo tiene).
    "/admin/tramite/{tramite_id}/pase":     "tramites_recibidos",
    "/admin/tramites-nuevos-cantidad":      "tramites_recibidos",
    "/admin/tramites/listado.csv":          "tramites_recibidos",

    # Las 3 subpestañas de Empleadores, cada una con su permiso.
    "/admin/empleador":                     "emp_empresas",
    "/admin/empleador/baja":                "emp_empresas",
    "/admin/empleador/alta-logica":         "emp_empresas",
    "/admin/empleador/confirmar-identidad": "emp_empresas",
    "/admin/empleador/restablecer-clave":   "emp_empresas",
    "/admin/empleador/importar-cuits":      "emp_empresas",
    "/admin/notificacion-empresa":          "emp_notificaciones",
    "/admin/notificacion-empresa/preview":  "emp_notificaciones",
    "/admin/notificacion-empresa/{notificacion_empleador_id}/destinatarios": "emp_notificaciones",
    "/admin/tramite-tipo-empresa":          "emp_tramites_formularios",
    "/admin/tramite-tipo-empresa/borrar":   "emp_tramites_formularios",
    "/admin/tramite-empresa/{tramite_id}":  "emp_tramites_recibidos",
    "/admin/tramite-empresa/{tramite_id}/estado": "emp_tramites_recibidos",
    "/admin/tramite-empresa/{tramite_id}/nota":   "emp_tramites_recibidos",
    "/admin/tramites-empresa-nuevos-cantidad":    "emp_tramites_recibidos",

    # Convenio (RAG). Cargar y reindexar documentos es tarea de quien
    # administra el contenido, no de quien contesta trámites.
    "/admin/convenio":                                  "convenio",
    "/admin/convenio/documento":                        "convenio",
    "/admin/convenio/documento/{documento_id}/estado":     "convenio",
    "/admin/convenio/documento/{documento_id}/fragmentos": "convenio",
    "/admin/convenio/documento/{documento_id}/vigencia":   "convenio",
    "/admin/convenio/documento/{documento_id}/borrar":     "convenio",
    "/admin/convenio/documento/{documento_id}/reindexar":  "convenio",
    "/admin/convenio/{convenio_id}/anteriores":            "convenio",

    # Panel Sindical. Son todos endpoints de agregados que alimentan la
    # misma página; no tiene sentido partirlos en permisos distintos. El
    # explorador conserva ADEMÁS su gate de módulo propio
    # (_exigir_dashboard_detalle), que existe para el día que dashboard se
    # parta en STD y PRO -- son dos ejes: el módulo dice qué contrató el
    # sindicato, la sección quién puede entrar.
    "/admin/dashboard/asistente":              "dashboard",
    "/admin/dashboard/kpis":                   "dashboard",
    "/admin/dashboard/serie-recibos":          "dashboard",
    "/admin/dashboard/validacion":             "dashboard",
    "/admin/dashboard/diferencias-empresa":    "dashboard",
    "/admin/dashboard/tramites-seccional":     "dashboard",
    "/admin/dashboard/notificaciones":         "dashboard",
    "/admin/dashboard/formato-semana":         "dashboard",
    "/admin/dashboard/semaforo":               "dashboard",
    "/admin/dashboard/seccionales-geo":        "dashboard",
    "/admin/dashboard/consultas":              "dashboard",
    "/admin/dashboard/explorador/{fuente}":    "dashboard",
    "/admin/dashboard/afiliados":              "dashboard",
    "/admin/dashboard/filtros":                "dashboard",
    "/admin/dashboard/detalle/recibo/{recibo_id}":    "dashboard",
    "/admin/dashboard/detalle/tramite/{tramite_id}":  "dashboard",
    "/admin/dashboard/detalle/notificaciones":        "dashboard",
    "/admin/dashboard/detalle/notificacion/{notificacion_id}/destinatarios": "dashboard",
    "/admin/dashboard/detalle/consulta/{consulta_id}": "dashboard",
}

# Las únicas rutas de /admin que no exigen sección: entrar, salir, y las
# páginas que se arman con lo que cada uno puede ver. Gatearlas dejaría a un
# usuario de área sin poder ni siquiera abrir el panel.
#
# /admin/dashboard está acá por la misma razón que /admin, no por descuido:
# es una PÁGINA, y ya resuelve la falta de módulo mandando de vuelta al
# panel en vez de tirar 403. Su permiso se chequea adentro del handler, con
# el mismo criterio -- una pantalla que redirige es mejor que un 403 seco.
# Sus endpoints de datos (/admin/dashboard/*) sí están todos gateados.
# /admin/dashboard-v2 (la dirección del piloto de la v2) solo redirige a
# /admin/dashboard, que es la que chequea.
RUTAS_ADMIN_SIN_PERMISO = {"/admin", "/admin/inicio", "/admin/login", "/admin/salir",
                           # «Continuar con Google»: es ENTRAR, antes de toda sesión.
                           "/admin/google",
                           "/admin/dashboard", "/admin/dashboard-v2",
                           "/admin/elegir", "/admin/cambiar-sindicato",
                           # Cada operador elige SU modelo de diseño: es una
                           # preferencia de la persona, no una sección del panel.
                           "/admin/apariencia/mia",
                           # La clave es de la persona, no una sección: elegir
                           # la propia en el primer ingreso (todavía sin
                           # sesión, la puerta es un token firmado) y
                           # cambiarla después desde Tu cuenta.
                           "/admin/cambiar-clave", "/admin/cuenta/clave",
                           # El mail con que entra con Google también es de la
                           # persona (CuentaPanel.mail), no una sección.
                           "/admin/cuenta/mail"}


def _sin_permiso(mensaje: str) -> HTTPException:
    """403 marcado como "esto es un permiso que no tenés", para que el
    handler lo mande al panel con un aviso en vez de dejar el JSON crudo en
    pantalla completa (entrada 2 del BACKLOG).

    Vive a nivel de módulo y no adentro de `_exigir_permiso_de_ruta` por dos
    razones. La primera es un bug: definida ahí adentro, la usaba una línea
    ANTERIOR a su propio `def` -- la de la ruta sin clasificar -- así que ese
    camino, que es la mitad que importa del "falla cerrado", moría con
    UnboundLocalError y devolvía 500 en vez de 403. La segunda es que los
    otros dos porteros (`_exigir_super_admin` y `_exigir_alcance_seccional`)
    necesitan el mismo marcador: sin él, al admin local que intenta algo que
    no le corresponde le quedaba el JSON crudo en la cara.
    """
    e = HTTPException(403, mensaje)
    e.codigo = "sinpermiso"
    return e


def _exigir_permiso_de_ruta(request: Request, ses: dict) -> None:
    """Chequea que el usuario de la sesión pueda tocar ESTA ruta.

    La sección sale de PERMISOS_RUTAS usando la ruta que FastAPI matcheó
    (`request.scope["route"].path`), no la URL escrita: así
    "/admin/tramite/57/nota" se resuelve por "/admin/tramite/{tramite_id}/nota"
    y no hay que parsear nada a mano."""
    ruta = getattr(request.scope.get("route"), "path", "")
    if ruta in RUTAS_ADMIN_SIN_PERMISO:
        return
    seccion = PERMISOS_RUTAS.get(ruta)
    if not seccion:
        # Ruta sin clasificar: se rechaza. Es la mitad que importa del
        # "falla cerrado" -- una ruta nueva nace cerrada, no abierta.
        raise _sin_permiso("Esta sección del panel no está habilitada.")
    uid = ses.get("uid", 0)
    if seccion == SECCION_SUPER_ADMIN:
        # Entran los DOS administradores: el general y el de seccional. Lo
        # que los distingue no es la puerta sino el ALCANCE de lo que
        # pueden tocar del otro lado, que lo imponen las rutas con
        # _exigir_alcance_area / _exigir_alcance_usuario. Si el corte fuera
        # acá, el admin local no podría administrar nada de su delegación,
        # que es todo el sentido del rol.
        if not db.administra_areas_y_usuarios(uid):
            raise _sin_permiso("Solo un administrador del sindicato puede hacer esto.")
        return
    if not db.tiene_permiso(uid, seccion):
        raise _sin_permiso("No tenés permiso para esta sección del panel.")
    # El catálogo del sindicato es de solo lectura para quien está acotado a
    # una seccional (PLAN_ALCANCE_SECCIONAL.md, bloque 5): lo ve, no lo edita.
    if (seccion in permisos_mod.SECCIONES_CATALOGO and request.method == "POST"
            and db.es_acotado(uid)):
        raise _sin_permiso("El catálogo del sindicato (conceptos, reglas, aprendizaje y "
                           "convenio) lo edita el administrador general.")


def exigir_sindicato(request: Request) -> int:
    """Devuelve el sindicato_id de la sesión, o lanza 403 si no hay sesión
    válida -- y, desde el sistema de Áreas, si el usuario no tiene el
    permiso que esta ruta exige (ver PERMISOS_RUTAS).

    Que el chequeo viva acá y no en cada ruta es a propósito: las 73 rutas
    del panel ya llamaban a esta función (algunas vía _exigir_dashboard),
    así que el gateo entró sin tocar ninguna, y una ruta nueva que se olvide
    de clasificar falla cerrada."""
    ses = sesion_actual(request, "sindicato")
    if not ses:
        raise HTTPException(403, "Necesitás iniciar sesión como administrador del sindicato.")
    _exigir_permiso_de_ruta(request, ses)
    return ses.get("sid", 0)


def exigir_plataforma(request: Request) -> None:
    """Lanza 403 si no hay sesión válida de plataforma. Mismo patrón que
    exigir_sindicato -- reemplaza el chequeo `if not ses or ses.get("rol")
    != "plataforma"` que estaba repetido literal en cada ruta de plataforma."""
    if not sesion_actual(request, "plataforma"):
        raise HTTPException(403, "Necesitás iniciar sesión como administrador de plataforma.")


def _contexto_convenio(sid: int, modulos: list) -> dict:
    """Datos del piloto de convenio para el panel, o vacío.

    El try/except cubre un caso concreto: que alguien prenda el módulo antes
    de que corra la migración. Sin él, esas consultas tumban TODO /admin con
    un 500 -- no solo la pestaña del convenio. Degradar a "no hay convenios"
    es mucho mejor que dejar al admin sin panel."""
    if "convenio" not in modulos:
        return {"convenios": [], "documentos_convenio": {}}
    try:
        convenios = db.convenios_del_sindicato(sid)
        return {"convenios": convenios,
                "documentos_convenio": {c["id"]: db.documentos_del_convenio(c["id"])
                                        for c in convenios}}
    except Exception as e:
        print(f"[convenio] no se pudieron leer los convenios ({type(e).__name__}). "
              f"¿Corrió `alembic upgrade head`?")
        return {"convenios": [], "documentos_convenio": {}}


@app.get("/admin", response_class=HTMLResponse)
def admin(request: Request):
    ses = sesion_actual(request, "sindicato")
    if not ses:
        return templates.TemplateResponse("admin_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})

    sid = ses.get("sid", 0)
    uid = ses.get("uid", 0)
    # El panel es UNA página con todos los paneles adentro: esconder pestañas
    # en el cliente NO es ningún control, porque los datos viajarían igual en
    # el HTML y se leen con Ver Código Fuente. Por eso cada consulta se
    # saltea si el usuario no tiene la sección -- queda la lista vacía y la
    # plantilla directamente no la renderiza.
    permisos = db.permisos_efectivos(uid)
    es_super_admin = db.es_super_admin(uid)
    # Los dos administradores entran a Áreas y Usuarios; lo que cambia es
    # cuánto ven ahí adentro (ver `alcance` más abajo).
    administra = db.administra_areas_y_usuarios(uid)

    def puede(*secciones) -> bool:
        return any(x in permisos for x in secciones)

    # Sobre qué seccionales opera quien mira (db.alcance_seccional): None =
    # todas, {id} = esa, set() = ninguna. Recorta el padrón, las
    # publicaciones, las seccionales, las áreas y los usuarios EN LA CONSULTA.
    alcance_propio = db.alcance_seccional(uid)

    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        # Los conceptos alimentan además los <select> de Fórmulas y el panel
        # de Aprendizaje, así que hacen falta para cualquiera de las tres.
        conceptos = s.exec(select(Concepto).where(Concepto.sindicato_id == sid)
                           .order_by(Concepto.codigo)).all() \
            if puede("conceptos", "formulas", "aprendizaje") else []
        formulas = s.exec(select(Formula).where(Formula.sindicato_id == sid)).all() \
            if puede("formulas") else []
        # Qué rubro sugieren los recibos para cada concepto (dónde leyó la IA
        # sus líneas): se propone al confirmar un pendiente y se marca el
        # revisado que está cargado en el rubro contrario. Con la misma
        # sesión del request, no una propia.
        rubro_visto = {}
        if puede("conceptos") and conceptos:
            vistas = db.secciones_vistas(s, sid)
            especificos = {(c.codigo.strip(), c.cuit_empleador) for c in conceptos
                           if c.cuit_empleador}
            for c in conceptos:
                propuesta = clasificacion_vista(db.secciones_del_concepto(
                    vistas, c.codigo, c.cuit_empleador, especificos))
                if propuesta:
                    rubro_visto[c.id] = propuesta
        # Reportes ya no viaja en el HTML: son miles de recibos y se piden
        # paginados a /admin/reportes/lista (anonimizados en el servidor).
        # Viene como dicts con el empadronamiento y la persona ya unidos
        # (db.padron_del_sindicato): el nombre y el domicilio son de la
        # persona, no de esta fila.
        #
        # Paginado en el servidor (auditoría de diseño G4-19): la página trae
        # solo los primeros 50; buscar y pasar de página lo hace
        # /admin/trabajadores/lista con el mismo recorte.
        padron = db.pagina_del_padron(s, sid, alcance_propio) \
            if puede("trabajadores") else None
        trabajadores = padron["filas"] if padron else []
        empleadores = s.exec(select(Empleador).where(Empleador.sindicato_id == sid)
                             .order_by(Empleador.activo.desc(), Empleador.razon_social)).all() \
            if puede("emp_empresas") else []
        # Nivel de fiabilidad de la cuenta de cada empresa (PLAN_REGISTRO.md),
        # por CUIT: una cuenta es de la persona jurídica, no de este sindicato.
        niveles_empleadores = {}
        if empleadores:
            for c in s.exec(select(CuentaEmpleador).where(
                    CuentaEmpleador.cuit.in_([e.cuit for e in empleadores]))).all():
                niveles_empleadores[c.cuit] = {
                    "tiene_cuenta": bool(c.clave_hash),
                    "nivel_fiabilidad": c.nivel_fiabilidad or 1,
                    "nivel_origen": c.nivel_origen or ""}
            # ¿Este sindicato responde por la cuenta? (db.responde_por): si la
            # empresa ya se registró y este padrón no la tenía cuando lo hizo,
            # la pantalla no muestra su nivel ni los botones.
            for e in empleadores:
                cta = niveles_empleadores.get(e.cuit)
                if cta:
                    cta["responde"] = db.responde_por(cta["tiene_cuenta"], e.registrado)
    # Conceptos con código provisorio (la IA no pudo leer el código del recibo):
    # nunca matchean por código, así que hay que revisarlos.
    provisorios = detectar_provisorios([
        {"id": c.id, "codigo": c.codigo, "nombre": c.nombre, "alias": c.alias or []}
        for c in conceptos
    ])
    # Conceptos genéricos (sin CUIT de empleador): son los únicos que una
    # Formula puede targetear directamente. Un concepto específico de un
    # empleador aporta su importe bajo su codigo_generico (ver validador.py,
    # codigo_efectivo), así que ESE código cuenta como "válido" para la
    # fórmula aunque ningún concepto lo tenga como codigo propio.
    genericos = [c for c in conceptos if not c.cuit_empleador]
    codigos_efectivos = {c.codigo_generico or c.codigo for c in conceptos}
    # Las seccionales aparecen en su propio CRUD y además como <select> de
    # destino en el alta de trabajador, Noticias, Beneficios y
    # Notificaciones: hace falta para cualquiera de esas.
    seccionales = db.seccionales_del_sindicato(sid) \
        if puede("seccionales", "trabajadores", "noticias", "beneficios",
                 "notificaciones", "tramites_formularios") or administra else []
    seccional_por_id = {sec["id"]: sec["nombre"] for sec in seccionales}
    # El CRUD de Seccionales muestra SOLO las del alcance de quien mira.
    # Antes listaba TODAS, con botones de Editar y Borrar en cada fila, para
    # cualquiera que tuviera la sección -- y el Admin de Seccional la tiene,
    # porque necesita editar la suya. El servidor rechazaba el intento, así
    # que no había agujero, pero la pantalla ofrecía lo que no se podía
    # hacer y encima dejaba ver las delegaciones ajenas.
    seccionales_visibles = [
        x for x in seccionales
        if alcance_propio is None or x["id"] in (alcance_propio or set())]
    modulos = _modulos_de(sid)
    # Áreas y Usuarios: la pantalla es de los dos administradores, así que
    # ni la lista de usuarios ni la de áreas se consultan para los demás.
    # Y para el admin de seccional se recortan a su alcance EN LA CONSULTA,
    # no en la plantilla: si el recorte viviera en el HTML, las áreas y los
    # CUIT de las otras delegaciones viajarían igual en la página.
    alcance = db.alcance_seccional(uid) if administra else set()
    # Las áreas las necesita además el constructor de Trámites, para elegir
    # el destino: quien arma formularios tiene que poder ver a qué áreas
    # rutear, aunque no administre usuarios. Su alcance sale igual de
    # alcance_seccional, así que un admin local no ve áreas de otras.
    arma_formularios = puede("tramites_formularios")
    alcance_areas = alcance if administra else (
        db.alcance_seccional(uid) if arma_formularios else set())
    areas = db.areas_del_sindicato(sid, alcance_areas) \
        if (administra or arma_formularios) else []
    usuarios_sindicato = db.usuarios_del_sindicato(sid, alcance) if administra else []
    # Las seccionales sobre las que puede crear áreas y asignar gente.
    seccionales_alcance = [x for x in seccionales
                           if alcance_areas is None or x["id"] in (alcance_areas or set())] \
        if (administra or arma_formularios) else []
    # El catálogo que se le ofrece al armar un perfil: solo las secciones que
    # los módulos contratados habilitan, agrupadas para la pantalla. Se
    # recorta además a lo que el que asigna tiene -- nadie da lo que no
    # tiene, y ofrecérselo en pantalla para después descartarlo en el POST
    # sería mentirle.
    catalogo_permisos = permisos_mod.agrupar_para_ui(
        [x for x in permisos_mod.secciones_de_modulos(modulos) if x in permisos]
    ) if administra else []
    marca_sind = db.marca_sindicato(sid)
    return templates.TemplateResponse("admin.html", {
        "request": request, "sindicato": sind.nombre if sind else "",
        "apariencia": db.apariencia_de(sid, rol="panel", uid=ses.get("uid", 0)),
        # La pestaña Apariencia (PLAN_TEMAS.md, bloque 3) es del Super Admin:
        # para los demás no se consulta nada.
        "apariencia_sindicato": _apariencia_del_sindicato(sid, sind, marca_sind)
                                if es_super_admin and sind else None,
        "hoy": fechas.hoy_texto(),   # estado vigente / vencida de noticias y beneficios
        "marca": marca_sind, "marca_plataforma": db.marca_plataforma(),
        "iniciales": _iniciales_sindicato(sind.nombre if sind else ""),
        "conceptos": conceptos, "genericos": genericos, "codigos_efectivos": codigos_efectivos,
        "rubro_visto": rubro_visto,
        "formulas": formulas,
        "trabajadores": trabajadores, "padron": padron, "provincias": db.PROVINCIAS_AR,
        "niveles_empleadores": niveles_empleadores,
        # Sobre qué seccionales opera quien mira: None = todas, {id} = esa,
        # set() = ninguna. Los botones de cuenta solo se dibujan dentro.
        "alcance_propio": alcance_propio,
        "clausula_confidencialidad": bool(sind and sind.clausula_confidencialidad),
        "usuarios_sindicato": usuarios_sindicato,
        "usuario_id_sesion": uid,
        "permisos": permisos, "es_super_admin": es_super_admin,
        "administra_areas": administra,
        "seccionales_alcance": seccionales_alcance,
        "areas": areas, "catalogo_permisos": catalogo_permisos,
        "etiquetas_secciones": {k: v[0] for k, v in permisos_mod.SECCIONES.items()},
        "provisorios": provisorios,
        "debe_cambiar": ses.get("cambiar", False),
        "noticias": db.noticias_del_sindicato(sid, alcance_propio) if puede("noticias") else [],
        "beneficios": db.beneficios_del_sindicato(sid, alcance_propio) if puede("beneficios") else [],
        "notificaciones": db.notificaciones_del_sindicato(sid, usuario_id=uid)
                          if puede("notificaciones") else [],
        # Encuestas: la lista se recorta por alcance de seccional EN LA
        # CONSULTA (N18) -- si el recorte viviera en la plantilla, las
        # encuestas de las otras delegaciones viajarían igual en el HTML.
        "encuestas": db.encuestas_del_sindicato(sid, alcance=db.alcance_seccional(uid))
                     if puede("encuestas", "encuestas_resultados") else [],
        "encuestas_modos": encuestas.MODOS,
        "encuestas_cortes": {c: etiqueta for c, (etiqueta, _) in encuestas.CORTES.items()},
        "encuestas_tipos": {t: etiqueta for t, (etiqueta, _) in encuestas.TIPOS_PREGUNTA.items()},
        "encuestas_tipos_anonima": [t for t, _ in encuestas.tipos_para(encuestas.ANONIMA)],
        "encuestas_ayuda": encuestas.AYUDA_POR_TIPO,
        "encuestas_umbral": db.umbral_encuestas(),
        # Listas del sindicato: recortadas al alcance EN LA CONSULTA, como
        # las seccionales (una lista sin seccional la ve solo el alcance total).
        "listas": db.listas_del_sindicato(sid, alcance_propio) if puede("listas") else [],
        "plantillas_listas": listas_mod.resumen_plantillas() if puede("listas") else [],
        # Lo que el constructor de Trámites ofrece para una validación por
        # función: datos del sistema, funciones y listas con sus columnas.
        "catalogo_funcion": validaciones_tramite.catalogo_funcion(),
        "tipos_tramite": db.tipos_tramite_del_sindicato(sid, alcance=alcance_propio)
                         if puede("tramites_formularios", "tramites_recibidos") else [],
        # El catálogo es de solo lectura para quien está acotado (bloque 5).
        "catalogo_solo_lectura": alcance_propio is not None,
        "tramites": db.tramites_del_sindicato(sid, usuario_id=uid)
                    if puede("tramites_recibidos") else [],
        "tramites_nuevos": db.contar_tramites_nuevos(sid, uid)
                           if "tramites" in modulos and puede("tramites_recibidos") else 0,
        "estados_tramite": db.ESTADOS_TRAMITE, "estados_tramite_label": db.ESTADOS_TRAMITE_LABEL,
        "seccionales": seccionales, "seccional_por_id": seccional_por_id,
        "seccionales_visibles": seccionales_visibles,
        # Los textos de precisión los arma el servidor (geo.py) y no el JS,
        # por lo mismo que el disclaimer de Encuestas: el alta de seccional,
        # la ficha y la app del afiliado tienen que decir LO MISMO sobre qué
        # tan confiable es un globo.
        "etiquetas_precision": geo.ETIQUETAS_PRECISION,
        "ayuda_precision": geo.AYUDA_PRECISION,
        "ayuda_guardada": geo.AYUDA_GUARDADA,
        "empleadores": empleadores,
        "notificaciones_empresa": db.notificaciones_empleador_del_sindicato(sid)
                                  if puede("emp_notificaciones") else [],
        "tipos_tramite_empresa": db.tipos_tramite_empleador_del_sindicato(sid)
                                 if puede("emp_tramites_formularios", "emp_tramites_recibidos") else [],
        "tramites_empresa": db.tramites_empleador_del_sindicato(sid)
                            if puede("emp_tramites_recibidos") else [],
        "tramites_empresa_nuevos": db.contar_tramites_empleador_nuevos(sid)
                                   if "empleadores" in modulos and puede("emp_tramites_recibidos") else 0,
        "modulos": modulos,
        # Piloto de RAG: solo si el sindicato tiene el módulo habilitado.
        **(_contexto_convenio(sid, modulos) if puede("convenio")
           else {"convenios": [], "documentos_convenio": {}}),
        "version": VERSION_ADMIN, "fecha_version": FECHA_VERSION,
    })


# ---------- Panel Sindical (PLAN_DASHBOARD_V2.md) ----------
# Desde el 2026-10-25 (decisión de SDN) la v2, hecha con Preact + htm sin
# build, ES el Panel Sindical: reemplazó a la v1 (dashboard.html +
# dashboard.js, borrados) y existe en todos los entornos. Pide sus datos a
# los endpoints /admin/dashboard/* de siempre (línea roja 1 del plan: el
# backend no se tocó), así que acá solo vive la página.

# Las librerías vendoreadas, por el nombre con que las importa el código.
# `hooks.module.js` importa "preact" por nombre: sin esta entrada no carga.
_VENDOR_PANEL_V2 = {
    "preact": "vendor/preact/preact.module.js",
    "preact/hooks": "vendor/preact/hooks.module.js",
    "htm": "vendor/preact/htm.module.js",
}


def _importmap_panel_v2() -> str:
    """El importmap del panel (D3): cada módulo se importa POR NOMBRE y el mapa
    lo traduce a su archivo de /static CON su sello `?v=`. Un `import
    "./filtros.js"` saldría sin sello y quedaría cacheado una hora después de
    un deploy: la página nueva con un módulo viejo. Los módulos propios salen
    de recorrer static/panel_v2/, así que un archivo nuevo entra solo
    (`panel/<nombre>`); test_dashboard_v2.py exige que todo import resuelva."""
    import json
    imports = {nombre: _url_static(ruta) for nombre, ruta in _VENDOR_PANEL_V2.items()}
    for js in sorted((Path("static") / "panel_v2").glob("*.js")):
        imports[f"panel/{js.stem}"] = _url_static(f"panel_v2/{js.name}")
    return json.dumps({"imports": imports}, ensure_ascii=False)


def _precarga_panel_v2() -> list:
    """Las URL del importmap, para `<link rel="modulepreload">`: sin esto el
    navegador descubre los módulos en cascada (app.js, después lo que importa,
    después preact) y cada escalón es un viaje de ida y vuelta al servidor.
    Con la precarga salen todos juntos, en paralelo."""
    import json
    return list(json.loads(_importmap_panel_v2())["imports"].values())


@app.get("/admin/dashboard", response_class=HTMLResponse)
def admin_dashboard_pagina(request: Request):
    """Página del Panel Sindical (docs/DASHBOARD.md, PLAN_DASHBOARD_V2.md). Los
    datos NO viajan acá: los pide static/panel_v2/ a los endpoints de
    agregados. Sin sesión -> login; sin módulo o sin permiso -> de vuelta al
    panel."""
    ses = sesion_actual(request, "sindicato")
    if not ses:
        return templates.TemplateResponse("admin_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})
    sid = ses.get("sid", 0)
    # Módulo Y sección: el módulo dice qué contrató el sindicato, la sección
    # quién de adentro puede entrar. Redirige en vez de tirar 403 porque es
    # una pantalla, no un endpoint -- mismo criterio que la falta de módulo.
    if not db.modulo_habilitado(sid, "dashboard") \
            or not db.tiene_permiso(ses.get("uid", 0), "dashboard"):
        return RedirectResponse("/admin", status_code=303)
    marca = db.marca_sindicato(sid)
    return templates.TemplateResponse("dashboard_v2.html", {
        "request": request, "sindicato": marca.get("nombre", ""),
        "marca": marca, "marca_plataforma": db.marca_plataforma(),
        "iniciales": _iniciales_sindicato(marca.get("nombre", "")),
        # El modelo de diseño y la paleta del operador, como el resto del
        # panel (PLAN_TEMAS.md): el tablero se pinta igual que /admin.
        "apariencia": db.apariencia_de(sid, rol="panel", uid=ses.get("uid", 0)),
        # El carril de consultas se decide en el SERVIDOR: con el flag
        # apagado, ni el KPI ni el panel ni la pestaña llegan al HTML.
        "consultas_bot": db.config_dashboard()["consultas_bot_habilitado"],
        # Asistente del Panel (docs/ASISTENTE_PANEL.md): sin API key en el
        # entorno, ni el botón ni el cajón llegan al HTML.
        "asistente": asistente.disponible(),
        # **El "hoy" del panel sale de acá y no del reloj del navegador**
        # (2026-09-13). El JS lo armaba con `new Date()`, y el servidor valida
        # el rango contra la hora de Buenos Aires (`dashboard.parsear_filtros`
        # rechaza un `hasta` futuro): cualquier dispositivo adelantado -- uno
        # al este de Argentina, o con el reloj en UTC entre las 21 y la
        # medianoche -- pedía "mañana", cada endpoint devolvía 422 y el panel
        # se quedaba con todos los indicadores en "—" sin decir nada. Es la
        # misma regla que `fechas.py` impone en el backend, del lado del
        # cliente: la fecha la decide el servidor.
        "hoy": fechas.hoy_texto(),
        "importmap": _importmap_panel_v2(),
        "precarga": _precarga_panel_v2(),
        "version": VERSION_ADMIN, "fecha_version": FECHA_VERSION,
    })


@app.get("/admin/dashboard-v2")
def admin_dashboard_v2_pagina(request: Request):
    """La dirección del piloto de la v2. Desde que la v2 es EL Panel Sindical
    redirige a /admin/dashboard con los mismos filtros, para no romper los
    enlaces guardados. Las puertas las pone la página de destino."""
    destino = "/admin/dashboard" + (("?" + request.url.query) if request.url.query else "")
    return RedirectResponse(destino, status_code=303)


@app.get("/admin/inicio", response_class=HTMLResponse)
def admin_inicio(request: Request):
    ses = sesion_actual(request, "sindicato")
    if not ses:
        return templates.TemplateResponse("admin_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})

    sid = ses.get("sid", 0)
    marca = db.marca_sindicato(sid)
    with db.get_session() as s:
        usuario = s.get(UsuarioSindicato, ses.get("uid", 0))
    nombre_admin = (usuario.nombre if usuario else "") or ""
    modulos = _modulos_de(sid)
    # La portada es una pantalla exenta del gateo (si no, un usuario de área
    # no podría ni entrar), pero sus tarjetas sí se recortan: mostrar un
    # acceso que al tocarlo rebota con 403 es peor que no mostrarlo.
    permisos = db.permisos_efectivos(ses.get("uid", 0))
    es_super_admin = db.es_super_admin(ses.get("uid", 0))
    tramites_nuevos = db.contar_tramites_nuevos(sid, ses.get("uid", 0)) \
        if "tramites" in modulos and "tramites_recibidos" in permisos else 0
    tramites_empresa_nuevos = db.contar_tramites_empleador_nuevos(sid) \
        if "empleadores" in modulos and "emp_tramites_recibidos" in permisos else 0
    # Ficha del operador para el círculo de perfil de la portada (2026-09-23,
    # pedido de Sd: el mismo lugar que en la app del afiliado). Es de LECTURA:
    # el usuario del sindicato no edita sus datos desde acá.
    #
    # La FOTO sale de `CuentaTrabajador`, o sea del CUIL, no de una copia del
    # usuario del panel: quien trabaja en el gremio y además está afiliado
    # tiene una sola foto, igual que tiene un solo domicilio. Quien no está
    # en el padrón (caso real, no un error) simplemente no tiene.
    cuil_admin = (usuario.cuil if usuario else "") or ""
    rol_admin = ("Super Admin" if es_super_admin else
                 ("Admin de Seccional" if usuario and usuario.es_admin_seccional
                  else "Usuario de área"))
    sec_admin = db.seccional_del_sindicato(sid, usuario.seccional_id) \
        if usuario and usuario.seccional_id else None
    area_admin = ""
    if usuario and usuario.area_id:
        for a in db.areas_del_sindicato(sid):
            if a["id"] == usuario.area_id:
                area_admin = a["nombre"]
                break
    apariencia = db.apariencia_de(sid, cuil_admin, rol="panel")
    # La línea de estado de cada acceso (auditoría de diseño G4-01): un dato
    # contado en el servidor, con el mismo recorte que la pestaña.
    estado_accesos = db.estado_portada_panel(sid, ses.get("uid", 0), modulos, permisos,
                                             tramites_nuevos=tramites_nuevos)
    return templates.TemplateResponse("admin_portada.html", {
        "estado_accesos": estado_accesos,
        "permisos": permisos, "es_super_admin": es_super_admin,
        "apariencia": apariencia,
        "foto_portada": _url_foto_portada(sid, apariencia["tema"]),
        # "Tu modelo" en Tu cuenta: cada operador elige el suyo
        # (POST /admin/apariencia/mia), sea cual sea su rol.
        "temas_catalogo": temas.TEMAS,
        "request": request, "sindicato": marca.get("nombre", ""),
        "marca": marca, "marca_plataforma": db.marca_plataforma(),
        "iniciales": _iniciales_sindicato(marca.get("nombre", "")),
        "primer_nombre": nombre_persona.primer_nombre(nombre_admin) or "Admin",
        "nombre_admin": nombre_admin,
        "usuario_admin": (usuario.usuario if usuario else ""),
        "cuil_admin": cuil_admin,
        "mail_panel": db.mail_panel_de(cuil_admin),
        # El mail confirmado de su cuenta de afiliado (si esa cuenta prueba su
        # identidad): el panel ya lo reconoce, no hace falta cargarlo de nuevo.
        "mail_perfil_afiliado": db.mail_sso_de(cuil_admin) if cuil_admin else "",
        "rol_admin": rol_admin,
        "seccional_admin": (sec_admin["nombre"] if sec_admin else ""),
        "area_admin": area_admin,
        "tiene_foto_perfil": bool(cuil_admin and db.tiene_foto_trabajador(cuil_admin)),
        "trabaja_en_varios": bool(cuil_admin) and len(db.sindicatos_del_operador(cuil_admin)) > 1,
        "tramites_nuevos": tramites_nuevos,
        "tramites_empresa_nuevos": tramites_empresa_nuevos,
        "modulos": modulos,
        "version": VERSION_ADMIN, "fecha_version": FECHA_VERSION,
    })


@app.post("/admin/login")
def admin_login(request: Request, usuario: str = Form(...), clave: str = Form(...)):
    """Una persona, una clave (2026-10-17): la clave se valida contra la
    CUENTA del CUIL (`CuentaPanel`), no contra un usuario de un sindicato.
    Si la persona trabaja en un solo sindicato entra directo; si trabaja en
    varios, elige a cuál, igual que el afiliado con pluriempleo.

    Antes se buscaba la primera fila con ese CUIL en CUALQUIER sindicato y la
    clave se probaba solo contra esa: quien estaba en dos gremios entraba a
    uno solo, y a cuál lo decidía el orden de la base."""
    if _login_bloqueado(request):
        return RedirectResponse("/admin?error=espera", status_code=303)
    cuil = _norm_cuil(usuario)   # todos los usuarios se identifican con CUIT/CUIL
    cuenta = db.cuenta_panel(cuil)
    if not cuenta or not cuenta.clave_hash or not auth.verificar_clave(clave, cuenta.clave_hash):
        _login_fallo(request)
        return RedirectResponse("/admin?error=1", status_code=303)
    opciones = db.sindicatos_del_operador(cuil)
    if not opciones:
        # Clave correcta pero sin ningún usuario activo: se contesta igual
        # que una clave mala, para no confirmar que la cuenta existe.
        _login_fallo(request)
        return RedirectResponse("/admin?error=1", status_code=303)
    _login_ok(request)
    if auth.necesita_rehash(cuenta.clave_hash):
        _rehash_de_cuenta(db.CuentaPanel, cuenta.id, clave)
    if cuenta.debe_cambiar_clave:
        # La clave es transitoria: la escribió quien dio el alta (o la
        # restableció) y la persona no la eligió. NO se abre la sesión hasta
        # que ponga la suya (2026-11-06). Mismo patrón que el afiliado: un
        # token firmado de 10 minutos que solo sirve para esa pantalla.
        token = auth.firmar_paso({"cuil": cuil}, minutos=10, proposito=_PROPOSITO_CAMBIO_CLAVE_PANEL)
        return RedirectResponse(f"/admin/cambiar-clave?token={token}", status_code=303)
    return _seguir_al_panel(cuil, opciones)


_PROPOSITO_ELEGIR_PANEL = "elegir_panel"
_PROPOSITO_CAMBIO_CLAVE_PANEL = "cambio_clave_panel"

# Mínimo de la clave que elige el operador. Más alto que el del afiliado
# (CLAVE_MINIMA = 6): el panel maneja el padrón y los trámites de todo un
# gremio. Es el mismo piso que ya tiene la clave transitoria de plataforma.
CLAVE_MINIMA_PANEL = 8


def _seguir_al_panel(cuil: str, opciones: list):
    """Con la clave ya resuelta: un solo sindicato entra directo, varios
    eligen a cuál. Lo comparten el login y el cambio de la clave inicial."""
    if len(opciones) == 1:
        return _abrir_sesion_panel(opciones[0]["usuario_id"])
    token = auth.firmar_paso({"cuil": cuil}, minutos=10, proposito=_PROPOSITO_ELEGIR_PANEL)
    return RedirectResponse(f"/admin/elegir?token={token}", status_code=303)


def _pagina_clave_panel(request: Request, token: str, error: str = "", status: int = 200):
    d = auth.leer_paso(token, _PROPOSITO_CAMBIO_CLAVE_PANEL)
    vigente = bool(d and d.get("cuil"))
    return templates.TemplateResponse("admin_cambiar_clave.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "token": token if vigente else "", "vencido": not vigente, "error": error,
        "clave_minima": CLAVE_MINIMA_PANEL}, status_code=status)


@app.get("/admin/cambiar-clave", response_class=HTMLResponse)
def admin_cambiar_clave_pagina(request: Request, token: str = ""):
    """Primer ingreso (o ingreso tras un reseteo): elegir la clave propia."""
    return _pagina_clave_panel(request, token)


@app.post("/admin/cambiar-clave")
def admin_cambiar_clave(request: Request, token: str = Form(""), clave_actual: str = Form(""),
                        clave: str = Form(""), clave2: str = Form("")):
    """Reemplaza la clave transitoria por la que elige la persona y RECIÉN ahí
    abre la sesión (respetando el selector si trabaja en varios sindicatos).

    Se vuelve a verificar la transitoria acá y no solo en el login: es lo que
    impide que el token firmado, por sí solo, alcance para fijar una clave.
    Los intentos con una transitoria equivocada cuentan para el freno de
    los logins. El CUIL sale del token firmado, nunca de un campo del form."""
    if _login_bloqueado(request):
        return _pagina_clave_panel(request, token,
                                   "Demasiados intentos seguidos. Esperá un minuto y volvé a intentar.", 429)
    d = auth.leer_paso(token, _PROPOSITO_CAMBIO_CLAVE_PANEL)
    if not d or not d.get("cuil"):
        return _pagina_clave_panel(request, "")
    cuil = d["cuil"]
    if clave != clave2:
        return _pagina_clave_panel(request, token, "Las dos claves no coinciden.", 400)
    if len(clave) < CLAVE_MINIMA_PANEL:
        return _pagina_clave_panel(
            request, token, f"La clave nueva tiene que tener al menos {CLAVE_MINIMA_PANEL} caracteres.", 400)
    if clave == clave_actual:
        return _pagina_clave_panel(request, token, "Elegí una clave distinta de la transitoria.", 400)
    cuenta = db.cuenta_panel(cuil)
    opciones = db.sindicatos_del_operador(cuil)
    if not cuenta or not cuenta.debe_cambiar_clave or not opciones:
        return _pagina_clave_panel(request, "")      # ya la cambió, o se dio de baja
    if not auth.verificar_clave(clave_actual, cuenta.clave_hash):
        _login_fallo(request)
        return _pagina_clave_panel(request, token, "La clave transitoria no es correcta.", 400)
    db.fijar_clave_panel(cuil, auth.hashear_clave(clave), debe_cambiar=False)
    _login_ok(request)
    return _seguir_al_panel(cuil, opciones)


@app.post("/admin/cuenta/clave")
def admin_cuenta_clave(request: Request, clave_actual: str = Form(""), clave: str = Form(""),
                       clave2: str = Form("")):
    """«Cambiar mi clave» en Tu cuenta: la propia persona, con la sesión
    abierta, de cualquier rol (no es una sección del panel). Pide la clave
    actual: una sesión olvidada abierta no alcanza para quedarse con la
    cuenta. La clave es de la persona (CuentaPanel), así que el cambio vale
    para todos los sindicatos en los que trabaja. Responde JSON para el
    formulario de la portada."""
    exigir_sindicato(request)
    if _login_bloqueado(request):
        return JSONResponse({"error": "Demasiados intentos seguidos. Esperá un minuto y volvé a intentar."},
                            status_code=429)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, _uid_sesion(request))
        cuil = u.cuil if u else ""
    cuenta = db.cuenta_panel(cuil) if cuil else None
    if not cuenta:
        return JSONResponse({"error": "Tu cuenta no tiene una clave propia para cambiar."}, status_code=400)
    if not auth.verificar_clave(clave_actual, cuenta.clave_hash):
        _login_fallo(request)
        return JSONResponse({"error": "La clave actual no es correcta."}, status_code=400)
    if clave != clave2:
        return JSONResponse({"error": "Las dos claves nuevas no coinciden."}, status_code=400)
    if len(clave) < CLAVE_MINIMA_PANEL:
        return JSONResponse({"error": f"La clave nueva tiene que tener al menos {CLAVE_MINIMA_PANEL} caracteres."},
                            status_code=400)
    if clave == clave_actual:
        return JSONResponse({"error": "La clave nueva tiene que ser distinta de la actual."}, status_code=400)
    db.fijar_clave_panel(cuil, auth.hashear_clave(clave), debe_cambiar=False)
    _login_ok(request)
    log.info("panel: cambio de clave propia, usuario %s", _uid_sesion(request))
    return {"ok": True}


@app.post("/admin/cuenta/mail")
def admin_cuenta_mail(request: Request, clave_actual: str = Form(""), mail: str = Form("")):
    """«Mi mail» en Tu cuenta: la propia persona carga, cambia o borra el mail de
    su cuenta (el que Google verifica para entrar al panel). Pide la clave actual
    por lo mismo que el cambio de clave: una sesión robada no alcanza para atarle
    a la cuenta un Google ajeno. Al cambiarlo se suelta el vínculo con Google.
    Vale para todos los sindicatos en los que trabaja. Responde JSON."""
    exigir_sindicato(request)
    if _login_bloqueado(request):
        return JSONResponse({"error": "Demasiados intentos seguidos. Esperá un minuto y volvé a intentar."},
                            status_code=429)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, _uid_sesion(request))
        cuil = u.cuil if u else ""
    cuenta = db.cuenta_panel(cuil) if cuil else None
    if not cuenta:
        return JSONResponse({"error": "Tu cuenta no tiene una clave propia."}, status_code=400)
    if not auth.verificar_clave(clave_actual, cuenta.clave_hash):
        _login_fallo(request)
        return JSONResponse({"error": "La clave actual no es correcta."}, status_code=400)
    mail = (mail or "").strip()
    if mail and not correo.destino_valido(mail):
        return JSONResponse({"error": "Ese mail no parece válido: revisalo."}, status_code=400)
    db.guardar_mail_panel(cuil, mail, solo_si_vacio=False)
    _login_ok(request)
    log.info("panel: cambio de mail propio, usuario %s", _uid_sesion(request))
    return {"ok": True, "mail": mail.lower()}


def _abrir_sesion_panel(usuario_id: int):
    """Abre la sesión del panel para ESE usuario (un sindicato) y lleva a
    la portada. Lo comparten el login directo y el selector."""
    with db.get_session() as s:
        user = s.get(UsuarioSindicato, usuario_id)
        token = auth.crear_sesion("sindicato", id_usuario=user.id, sindicato_id=user.sindicato_id)
        sid = user.sindicato_id
    db.registrar_acceso("admin", sindicato_id=sid)
    resp = RedirectResponse("/admin/inicio", status_code=303)
    set_cookie_segura(resp, COOKIE_SINDICATO, token)
    return resp


@app.get("/admin/elegir", response_class=HTMLResponse)
def admin_elegir(request: Request, token: str = ""):
    """El selector de sindicato de quien trabaja en más de uno. El CUIL viaja
    en un token firmado de 10 minutos que solo sirve para esta pantalla:
    nunca en la URL ni en un campo oculto sin firmar."""
    datos = auth.leer_paso(token, _PROPOSITO_ELEGIR_PANEL)
    if not datos:
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse("admin_elegir.html", {
        "request": request, "token": token,
        "opciones": db.sindicatos_del_operador(datos.get("cuil", "")),
        "marca_plataforma": db.marca_plataforma()})


@app.post("/admin/elegir")
def admin_elegir_post(token: str = Form(...), usuario_id: int = Form(...)):
    """Abre la sesión en el sindicato elegido, solo si ese usuario es de la
    persona del token y sigue activo: el id viaja en el form y se valida."""
    datos = auth.leer_paso(token, _PROPOSITO_ELEGIR_PANEL)
    if not datos:
        return RedirectResponse("/admin", status_code=303)
    validos = {o["usuario_id"] for o in db.sindicatos_del_operador(datos.get("cuil", ""))}
    if usuario_id not in validos:
        return RedirectResponse("/admin", status_code=303)
    return _abrir_sesion_panel(usuario_id)


@app.get("/admin/cambiar-sindicato")
def admin_cambiar_sindicato(request: Request):
    """Desde la portada, volver al selector sin pedir la clave otra vez: la
    sesión vigente ya dice quién es la persona."""
    ses = sesion_actual(request, "sindicato")
    if not ses:
        return RedirectResponse("/admin", status_code=303)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, ses.get("uid", 0))
        cuil = u.cuil if u else ""
    if len(db.sindicatos_del_operador(cuil)) < 2:
        return RedirectResponse("/admin/inicio", status_code=303)
    token = auth.firmar_paso({"cuil": cuil}, minutos=10, proposito=_PROPOSITO_ELEGIR_PANEL)
    resp = RedirectResponse(f"/admin/elegir?token={token}", status_code=303)
    resp.delete_cookie(COOKIE_SINDICATO)
    return resp


@app.get("/admin/salir")
def admin_salir():
    resp = RedirectResponse("/admin", status_code=303)
    resp.delete_cookie(COOKIE_SINDICATO)
    return resp


@app.post("/admin/trabajador")
def admin_trabajador_alta(
    request: Request,
    id: str = Form(""), cuil: str = Form(...), nombre: str = Form(""),
    apellidos: str = Form(""), nombres: str = Form(""),
    calle: str = Form(""), numero: str = Form(""), piso_depto: str = Form(""),
    localidad: str = Form(""), provincia: str = Form(""), codigo_postal: str = Form(""),
    latitud: str = Form(""), longitud: str = Form(""), precision_geo: str = Form(""),
    telefono: str = Form(""), mail: str = Form(""),
    vigencia_credencial: str = Form(""), seccional_id: str = Form(""),
    cuit_empleador: str = Form(""),
    fecha_afiliacion: str = Form(""), fecha_nacimiento: str = Form(""),
    lab_calle: str = Form(""), lab_numero: str = Form(""), lab_piso_depto: str = Form(""),
    lab_localidad: str = Form(""), lab_provincia: str = Form(""), lab_codigo_postal: str = Form(""),
):
    """Alta o modificación manual de un trabajador. Obligatorios: cuil,
    nombre y **provincia y localidad** (geo.OBLIGATORIOS_AFILIADO).

    **Domicilio laboral** (`lab_*`, opcional): dónde trabaja el afiliado. Es
    del EMPADRONAMIENTO (como el CUIT del empleador), no de la persona. Todo
    vacío = sin domicilio laboral; con algún campo cargado, provincia y
    localidad son obligatorias (`err=domiciliolaboral`). En la EDICIÓN el
    formulario llega precargado, así que un campo vacío BORRA, y se escribe
    siempre, aunque este padrón no responda por la cuenta de la persona: no es
    un dato personal sino del empadronamiento de este sindicato.

    Las dos fechas del padrón (PLAN_LISTAS_VALIDACIONES.md, D4) son
    opcionales y van cada una a su dueño: `fecha_afiliacion` al
    empadronamiento (es de ESTE gremio) y `fecha_nacimiento` a la persona,
    con la misma regla que el nombre y el domicilio (solo si este padrón
    responde por la cuenta). Una fecha ilegible frena el alta (`err=fecha`)
    en vez de guardarse como texto.

    El CUIL -- y el CUIT del empleador, si viene -- tienen que cumplir el
    dígito verificador (módulo 11, PLAN_CUIT_MOD11.md). En una EDICIÓN solo se
    exige si el número cambió: un padrón cargado antes de la regla tiene CUIL
    que no lo cumplen y corregirle un teléfono no puede chocar con eso.

    El domicilio usa la misma carga guiada y el mismo armado que el de la
    seccional (geo.campos_para_guardar): es la única forma de que el mismo
    domicilio no quede distinto según lo cargue el admin acá o el propio
    afiliado desde su perfil. Y desde 2026-09-13 exige lo mismo que le exige
    al afiliado: sin provincia ni localidad el sindicato no puede agrupar a
    su gente ni dirigir nada por seccional, y un padrón a medio llenar no se
    completa nunca. La calle, la altura y el globo en el mapa siguen siendo
    opcionales -- eso lo pone el afiliado desde su perfil, o el proceso de
    georreferenciación masiva."""
    sid = exigir_sindicato(request)
    cuil_norm = _norm_cuil(cuil)
    if len(cuil_norm) != 11 or not ((apellidos.strip() and nombres.strip()) or nombre.strip()):
        return RedirectResponse("/admin?err=datos#trabajadores", status_code=303)
    faltan = geo.faltan_campos({"provincia": provincia, "localidad": localidad})
    if faltan:
        return RedirectResponse("/admin?err=domicilio&faltan=" + quote(", ".join(faltan))
                                + "#trabajadores", status_code=303)
    laboral = {"lab_calle": lab_calle, "lab_numero": lab_numero,
               "lab_piso_depto": lab_piso_depto, "lab_localidad": lab_localidad,
               "lab_provincia": lab_provincia, "lab_codigo_postal": lab_codigo_postal}
    faltan_lab = geo.faltan_domicilio_laboral(laboral)
    if faltan_lab:
        return RedirectResponse("/admin?err=domiciliolaboral&faltan=" + quote(", ".join(faltan_lab))
                                + "#trabajadores", status_code=303)
    f_afiliacion = _fecha_formulario(fecha_afiliacion)
    f_nacimiento = _fecha_formulario(fecha_nacimiento)
    if f_afiliacion is None or f_nacimiento is None:
        return RedirectResponse("/admin?err=fecha#trabajadores", status_code=303)
    sec_id = int(seccional_id) if seccional_id else None
    domicilio = geo.campos_para_guardar(
        {"calle": calle, "numero": numero, "piso_depto": piso_depto,
         "localidad": localidad, "provincia": provincia, "codigo_postal": codigo_postal},
        precision_geo, latitud, longitud)
    datos_ajenos = False   # la cuenta es de una persona que este padrón no tenía al registrarse
    with db.get_session() as s:
        if sec_id and not s.exec(select(Seccional).where(
                Seccional.id == sec_id, Seccional.sindicato_id == sid)).first():
            sec_id = None  # seccional ajena o inexistente: se ignora, no se rechaza el alta
        # Un admin acotado solo carga gente EN su seccional (vacía = la suya;
        # otra = 403). PLAN_ALCANCE_SECCIONAL.md, bloque 1.
        sec_id = _seccional_en_alcance(request, sec_id)
        if id:  # modificación (solo si es de este sindicato)
            t = s.get(Trabajador, int(id))
            if t and t.sindicato_id == sid:
                # Y solo edita a quien ya alcanza.
                _exigir_alcance_seccional(request, t.seccional_id)
                # El CUIL NO se cambia desde una edición (E-IDENT-03): es la
                # identidad de la persona en todo el sistema y entre tablas
                # se une por texto. Cambiarlo acá movía solo esta fila y
                # dejaba atrás su cuenta, sus recibos, sus trámites y su
                # empadronamiento en otros gremios. Si está mal, se corrige
                # con regularizar_cuit.py, que lo cambia en todas las tablas
                # a la vez (PLAN_CUIT_MOD11.md). Reenviar el mismo número --
                # aunque no cumpla el verificador, como los de un lote -- no
                # frena la edición de los otros campos.
                if _norm_cuil(cuil_norm) != _norm_cuil(t.cuil):
                    return RedirectResponse("/admin?err=cuilfijo#trabajadores", status_code=303)
                if _cuit_mal(cuit_empleador, guardado=t.cuit_empleador, opcional=True):
                    return RedirectResponse("/admin?err=cuitempleador#trabajadores",
                                            status_code=303)
                t.vigencia_credencial = vigencia_credencial or None
                t.fecha_afiliacion = f_afiliacion or None
                t.seccional_id = sec_id
                t.cuit_empleador = _norm_cuil(cuit_empleador) or None   # sin guiones, como empleador.cuit
                # El domicilio laboral es del empadronamiento: se escribe
                # siempre (vacío borra), también si el padrón no responde por
                # la cuenta de la persona.
                db.escribir_domicilio_laboral(t, laboral)
                s.add(t)
                # El nombre, el domicilio y el contacto son de la PERSONA:
                # se escriben en un solo lugar y por eso el cambio se ve
                # también en los otros gremios donde esté empadronada. Es la
                # contracara de que no puedan existir dos versiones.
                # `mail_padron` es el que carga el SINDICATO (acá y en el alta
                # masiva, y en ningún otro lugar). El formulario de edición
                # llega precargado con el mail de CONTACTO, que la persona
                # puede haber cambiado desde su perfil: reenviarlo sin tocar
                # no puede convertirlo en "mail del padrón". Solo se escribe
                # cuando el admin lo CAMBIÓ.
                #
                # Salvo que la persona haya creado su cuenta ANTES de estar en
                # este padrón (`db.padron_responde_por`): sus datos son suyos y
                # un admin que cargó su CUIL a mano no los reescribe -- sobre
                # todo el mail del padrón, que es el canal de recuperación.
                if db.padron_responde_por(s, sid, t.cuil):
                    actual = db.asegurar_cuenta(s, t.cuil).mail or ""
                    cambio_mail = (mail or "").strip() != actual.strip()
                    # La fecha de nacimiento llega precargada como el resto:
                    # en blanco, acá SÍ borra (el admin la está viendo).
                    db.guardar_datos_personales(s, t.cuil, nombre=nombre,
                                                apellidos=apellidos, nombres=nombres,
                                                domicilio=domicilio, telefono=telefono, mail=mail,
                                                mail_padron=mail if cambio_mail else None,
                                                fecha_nacimiento=f_nacimiento)
                else:
                    datos_ajenos = True
        else:    # alta — evitar duplicado de CUIL en el mismo sindicato
            # Un número que NACE en el sistema: el CUIL con su verificador, y
            # el CUIT del empleador (opcional) también. Nada se escribió aún.
            if _cuil_mal(cuil_norm):
                return RedirectResponse("/admin?err=cuil#trabajadores", status_code=303)
            if _cuit_mal(cuit_empleador, opcional=True):
                return RedirectResponse("/admin?err=cuitempleador#trabajadores",
                                        status_code=303)
            existe = s.exec(select(Trabajador).where(
                Trabajador.sindicato_id == sid, Trabajador.cuil == cuil_norm)).first()
            if not existe:
                # Se decide ANTES de crear el empadronamiento. Si la persona ya
                # tiene cuenta con clave (se registró en otro gremio), este
                # padrón no responde por ella: se crea el empadronamiento y
                # nada más -- ni nombre, ni domicilio, ni teléfono, ni mails.
                responde = db.padron_responde_por(s, sid, cuil_norm)
                s.add(Trabajador(
                    sindicato_id=sid, cuil=cuil_norm,
                    vigencia_credencial=vigencia_credencial or None, seccional_id=sec_id,
                    cuit_empleador=_norm_cuil(cuit_empleador) or None,
                    fecha_afiliacion=f_afiliacion or None,
                    **geo.normalizar_domicilio_laboral(laboral)))
                if responde:
                    # En el alta, un mail en blanco NO borra el que ya hubiera
                    # cargado otro gremio para esta persona (`or None` = no tocar).
                    # La fecha de nacimiento, lo mismo.
                    db.guardar_datos_personales(s, cuil_norm, nombre=nombre,
                                                apellidos=apellidos, nombres=nombres,
                                                domicilio=domicilio, telefono=telefono, mail=mail,
                                                mail_padron=mail or None,
                                                fecha_nacimiento=f_nacimiento or None)
                else:
                    datos_ajenos = True
        s.commit()
    # Las dos altas pueden venir en cualquier orden: si a este CUIL ya se le
    # había dado usuario del panel, acá se arma el vínculo y se prende la
    # marca de empleado. Sin esto quedaría en el padrón sin marca, en
    # silencio.
    db.sincronizar_por_cuil(sid, cuil_norm)
    if datos_ajenos:
        return RedirectResponse("/admin?aviso=datosajenos#trabajadores", status_code=303)
    return RedirectResponse("/admin#trabajadores", status_code=303)


@app.post("/admin/trabajador/generar-credencial")
def admin_generar_credencial(request: Request, id: int = Form(...)):
    """El admin genera (o regenera) el código de credencial de un trabajador.
    Nunca es automático — siempre lo dispara este botón."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        t = s.get(Trabajador, id)
        if not t or t.sindicato_id != sid:
            raise HTTPException(403, "No autorizado")
        sind = s.get(Sindicato, sid)
    db.generar_codigo_credencial(id, sid, sind.nombre if sind else "")
    return RedirectResponse("/admin#trabajadores", status_code=303)


@app.post("/admin/trabajador/masivo")
def admin_trabajador_masivo(request: Request, lista: str = Form(...), ensayo: str = Form("")):
    """Alta masiva: una línea por trabajador, campos separados por coma.
    Orden: cuil, nombre, calle, numero, piso, localidad, provincia, telefono,
    mail, CP, seccional, fecha_afiliacion, fecha_nacimiento. Obligatorios los
    dos primeros (cuil y nombre).

    **Las dos fechas** (PLAN_LISTAS_VALIDACIONES.md, D4) van al final para
    que una planilla armada antes siga entrando igual. Son opcionales, pero
    una fecha que no se entiende deja la línea afuera (`omitidas`, con la
    línea a la vista): si entrara sin la fecha, el sindicato creería que la
    cargó. En un CUIL que YA está en el padrón, la fecha de afiliación sí se
    actualiza (es del empadronamiento, siempre de este gremio) y se cuenta en
    `fechasactualizadas`; la de nacimiento no, porque es de la persona y en
    esa línea no se tocan sus datos.

    **Nadie se geocodifica acá.** Cien direcciones a un pedido por segundo
    son cien segundos con el navegador colgado, y Nominatim bloqueando de
    paso. Las filas entran con el domicilio estructurado y `sin_geo`; el
    botón "Georreferenciar pendientes" las procesa después, de a una y en
    segundo plano.

    **La seccional se resuelve POR NOMBRE**, sin distinguir mayúsculas ni
    tildes: a una planilla se pega "Rosario", no el id 7. Una seccional que
    no existe en este sindicato se ignora en silencio y el trabajador queda
    sin asignar -- mismo criterio que el `seccional_id` del alta individual,
    que tampoco rechaza el alta entera por un campo opcional mal puesto.

    **Provincia y localidad son obligatorias también acá** (2026-09-13), pero
    por LÍNEA y no por lote: una planilla de 500 filas no se rechaza entera
    porque tres no traigan la provincia. Las que faltan quedan afuera y la
    pantalla dice cuántas y cuáles -- si se ignoraran en silencio, el
    sindicato creería que cargó 500 y tendría 497. Antes esta ruta ya
    descartaba en silencio las líneas sin CUIL o sin nombre; ahora el conteo
    vuelve y se ve.

    **El CUIL tiene que cumplir el dígito verificador** (módulo 11, cuit.py;
    PLAN_CUIT_MOD11.md): acá nacen números, así que una línea con un CUIL
    inválido queda afuera como las demás, pero se cuenta APARTE
    (`cuilinvalidos`) y la pantalla muestra cuáles son (`cuilmuestra`, hasta
    diez), porque el arreglo es distinto -- corregir un dígito, no completar
    una columna.

    **Un CUIL que ya está en el padrón de este sindicato** no es una alta ni
    una omitida si su línea trae mail: se actualiza SOLO su `mail_padron`
    (PLAN_REGISTRO.md, Q-6) y se cuenta aparte (`mailsactualizados`). Es la
    única vía del gremio para cargar el mail de quienes ya se registraron. Sin
    mail, el CUIL repetido sigue yendo a `omitidas`. En una alta nueva, un
    mail en blanco no borra el `mail_padron` que otro gremio ya hubiera cargado.

    **Ensayo** (`ensayo=1`, auditoría de diseño G4-26): la MISMA pasada por
    la lista, con las mismas reglas, pero sin escribir nada; devuelve JSON con
    cuántas líneas entran y, de las que quedan afuera, su número de línea, el
    texto y el motivo. Es lo que hace la pestaña Listas antes de cargar: así
    lo que el ensayo muestra es exactamente lo que la carga escribe, porque
    es el mismo código (cada escritura está detrás de `if not es_ensayo`).
    """
    sid = exigir_sindicato(request)
    es_ensayo = ensayo in ("1", "si", "true")
    # La lógica por fila es de `padron_carga.procesar`, compartida con la tarea
    # asistida de XSII (PAD-02): una sola implementación. Un admin acotado carga
    # solo en su seccional (`alcance`): una línea con otra seccional queda omitida
    # (y se informa), una sin seccional va a la suya.
    alcance = _alcance_de(request)
    filas = padron_carga.filas_de_lista(lista)
    with db.get_session() as s:
        r = padron_carga.procesar(s, sid, filas, alcance, ensayo=es_ensayo, cuil_mal=_cuil_mal)
        if es_ensayo:
            s.rollback()
            return {"lineas": r["lineas"], "altas": r["altas"],
                    "actualizaciones": r["actualizaciones"], "datos_ajenos": r["datos_ajenos"],
                    "afuera_total": len(r["afuera"]), "afuera": r["afuera"][:50]}
        s.commit()
    altas, omitidas, cuil_invalidos = r["altas"], r["omitidas"], r["cuil_invalidos"]
    mails_actualizados, fechas_actualizadas = r["mails_actualizados"], r["fechas_actualizadas"]
    datos_ajenos, fuera_de_alcance = r["datos_ajenos"], r["fuera_de_alcance"]
    # Las primeras tres líneas rechazadas alcanzan para que la persona vea el
    # patrón (casi siempre es la misma columna que falta en todas) sin armar
    # una query string de diez mil caracteres con la planilla entera.
    destino = f"/admin?altas={altas}"
    if mails_actualizados:
        destino += f"&mailsactualizados={mails_actualizados}"
    if fechas_actualizadas:
        destino += f"&fechasactualizadas={fechas_actualizadas}"
    if datos_ajenos:
        destino += f"&datosajenos={datos_ajenos}"
    if omitidas:
        destino += f"&omitidas={len(omitidas)}&muestra=" + quote(" | ".join(omitidas[:3]))
    if fuera_de_alcance:
        destino += f"&fueraalcance={fuera_de_alcance}"
    if cuil_invalidos:
        # Acá sí van todos (hasta diez): son CUIL de once números, no líneas
        # enteras, y la persona los tiene que poder corregir de a uno.
        muestra = ", ".join(cuil_invalidos[:10])
        if len(cuil_invalidos) > 10:
            muestra += f" y {len(cuil_invalidos) - 10} más"
        destino += (f"&cuilinvalidos={len(cuil_invalidos)}&cuilmuestra=" + quote(muestra))
    return RedirectResponse(destino + "#trabajadores", status_code=303)


@app.get("/admin/trabajadores/lista")
def admin_trabajadores_lista(request: Request, cuil: str = "", nombre: str = "",
                             declarados: str = "", pagina: int = 1):
    """Una página del padrón para la pestaña Trabajadores (auditoría de
    diseño G4-19): de a 50 y con el buscador consultando al servidor, en vez
    de dibujar el padrón entero en el HTML (en un gremio real son miles).

    Devuelve las filas ya dibujadas con la MISMA plantilla que usa la página
    (`_padron_filas.html`): los botones de cada fila dependen del alcance y
    de si este sindicato responde por la cuenta, y esa lógica no se duplica
    en JavaScript. El recorte por seccional es el de siempre
    (`db.pagina_del_padron` → `_consulta_padron`)."""
    sid = exigir_sindicato(request)
    uid = _uid_sesion(request)
    alcance = db.alcance_seccional(uid)
    administra = db.administra_areas_y_usuarios(uid)
    seccional_por_id = {sec["id"]: sec["nombre"] for sec in db.seccionales_del_sindicato(sid)}
    with db.get_session() as s:
        p = db.pagina_del_padron(s, sid, alcance, cuil=cuil[:20], nombre=nombre[:80],
                                 declarados=declarados in ("1", "si", "true"),
                                 pagina=max(1, pagina))
    html = templates.get_template("_padron_filas.html").render(
        trabajadores=p["filas"], alcance_propio=alcance, administra_areas=administra,
        seccional_por_id=seccional_por_id, etiquetas_precision=geo.ETIQUETAS_PRECISION,
        modulos=_modulos_de(sid),
        vacio_texto=("Nadie del padrón coincide con esa búsqueda."
                     if (cuil.strip() or nombre.strip() or declarados) else None))
    return {"html": html, "total": p["total"], "pagina": p["pagina"],
            "paginas": p["paginas"], "por_pagina": p["por_pagina"],
            "activos": p["activos"], "sin_registrar": p["sin_registrar"]}


@app.post("/admin/trabajador/georreferenciar-pendientes")
def admin_georreferenciar_pendientes(request: Request):
    """Ubica en el mapa a los afiliados que se cargaron sin coordenadas.

    Corre EN SEGUNDO PLANO, por lo mismo que la indexación del convenio no
    corre en el request: a un pedido por segundo, un padrón de 500 personas
    son más de ocho minutos, y ningún navegador espera eso. Se dispara un
    hilo y la pantalla consulta el avance.

    Solo toca filas `sin_geo` con localidad cargada, así que volver a
    apretarlo no rehace lo ya hecho ni pisa una ubicación puesta a mano.
    """
    sid = exigir_sindicato(request)
    # Un Admin de Seccional georreferencia SU padrón, no el del sindicato
    # entero: el alcance se aplica dentro de la consulta, como en todo el
    # resto del sistema de Áreas.
    return geo.georreferenciar_padron_en_segundo_plano(sid, _alcance_de(request))


@app.get("/admin/trabajador/georreferenciar-pendientes")
def admin_georreferenciar_estado(request: Request):
    """El avance del proceso de arriba, para la barra de progreso."""
    sid = exigir_sindicato(request)
    return db.estado_georreferenciacion(sid)


@app.post("/admin/trabajador/baja")
def admin_trabajador_baja(request: Request, id: int = Form(...)):
    """Baja lógica: marca inactivo sin borrar (recuperable)."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        t = s.get(Trabajador, id)
        if t and t.sindicato_id == sid:
            t.activo = False
            s.add(t); s.commit()
    return RedirectResponse("/admin#trabajadores", status_code=303)


@app.post("/admin/trabajador/alta-logica")
def admin_trabajador_reactivar(request: Request, id: int = Form(...)):
    """Reactiva un trabajador dado de baja."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        t = s.get(Trabajador, id)
        if t and t.sindicato_id == sid:
            t.activo = True
            s.add(t); s.commit()
    return RedirectResponse("/admin#trabajadores", status_code=303)


# ---------- Confirmar identidad y restablecer clave (PLAN_REGISTRO.md, 4.4) ----------
# Letras sin I ni O y dígitos sin 0 ni 1: la clave se dicta o se lee de una
# pantalla, y "0/O" o "1/l" son los errores de siempre.
_ALFABETO_CLAVE_TEMPORAL = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _clave_temporal_nueva() -> str:
    return "".join(secrets.choice(_ALFABETO_CLAVE_TEMPORAL) for _ in range(8))


def _pagina_clave_temporal(request: Request, quien: str, ident: str, volver: str, clave: str,
                           operador: bool = False):
    """La clave temporal se muestra UNA vez, en la respuesta del propio POST:
    no viaja en una URL (nada de redirect con la clave), no se guarda en
    claro en ningún lado y la página no se cachea. Recargar re-envía el POST
    y genera otra clave: la anterior deja de valer, así que no hay forma de
    volver a verla."""
    # Pantalla interior del panel: lleva el encabezado y la marca del sindicato
    # de quien opera (el sindicato sale de la sesión, nunca de un parámetro).
    ses = sesion_actual(request, "sindicato") or {}
    marca = db.marca_sindicato(ses.get("sid", 0))
    return templates.TemplateResponse(
        "clave_temporal.html",
        {"request": request, "quien": quien, "ident": ident, "clave": clave, "volver": volver,
         "operador": operador,
         "sindicato": marca.get("nombre", ""), "marca": marca,
         "marca_plataforma": db.marca_plataforma()},
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"})


def _cuenta_y_empadronamiento(request: Request, sid: int, cuil: str):
    """(empadronamiento, cuenta) de un afiliado DE ESTE sindicato y dentro del
    alcance de seccional de quien opera. 404 si no es del sindicato; 403 si es
    de otra seccional (mismo criterio que el resto de las rutas del panel)."""
    with db.get_session() as s:
        t = s.exec(select(Trabajador).where(
            Trabajador.sindicato_id == sid, Trabajador.cuil == cuil)).first()
        if not t:
            raise HTTPException(404, "Ese CUIL no está en el padrón de este sindicato.")
        _exigir_alcance_seccional(request, t.seccional_id)
    return t


@app.post("/admin/trabajador/confirmar-identidad")
def admin_trabajador_confirmar_identidad(request: Request, cuil: str = Form(...)):
    """Nivel 4: una persona del sindicato confirmó la identidad del afiliado
    en persona. Solo si ya tiene cuenta, y dentro de su alcance de seccional."""
    sid = exigir_sindicato(request)
    cuil = _norm_cuil(cuil)
    _cuenta_y_empadronamiento(request, sid, cuil)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        if not cuenta or not cuenta.clave_hash:
            return RedirectResponse("/admin?err=sincuenta#trabajadores", status_code=303)
        if not db.padron_responde_por(s, sid, cuil):
            return RedirectResponse("/admin?err=cuentaajena#trabajadores", status_code=303)
        db.subir_nivel(s, cuenta, "presencial")
        s.commit()
    log.info("panel: %s %s por usuario %s del sindicato %s",
             "confirmar-identidad", cuil, _uid_sesion(request), sid)
    return RedirectResponse("/admin?ok=identidad#trabajadores", status_code=303)


@app.post("/admin/trabajador/restablecer-clave")
def admin_trabajador_restablecer_clave(request: Request, cuil: str = Form(...)):
    """Pone una clave temporal de un solo uso a la cuenta de un afiliado (es lo
    que le devuelve la cuenta al afiliado real cuando alguien llegó primero).
    La clave se muestra una vez; el próximo ingreso obliga a cambiarla."""
    sid = exigir_sindicato(request)
    cuil = _norm_cuil(cuil)
    _cuenta_y_empadronamiento(request, sid, cuil)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        if not cuenta or not cuenta.clave_hash:
            return RedirectResponse("/admin?err=sincuenta#trabajadores", status_code=303)
        if not db.padron_responde_por(s, sid, cuil):
            return RedirectResponse("/admin?err=cuentaajena#trabajadores", status_code=303)
        clave = _clave_temporal_nueva()
        cuenta.clave_hash = auth.hashear_clave(clave)
        cuenta.clave_temporal = True
        # El ingreso con Google se corta junto con la clave: Google acepta
        # cualquier mail de la ficha, así que si alguien llegó primero con el
        # suyo no puede volver a entrar por ahí después de que el sindicato le
        # devuelve la cuenta a su dueño. Se borran el vínculo y los mails que
        # pudo cargar quien llegó primero (declarado y de contacto); el del
        # padrón, que es del sindicato, queda. La persona los vuelve a cargar.
        cuenta.google_sub = ""
        cuenta.mail_declarado = ""
        cuenta.mail_declarado_confirmado = ""
        cuenta.mail = ""
        s.add(cuenta)
        s.commit()
        nombre = cuenta.nombre or cuil
    log.info("panel: %s %s por usuario %s del sindicato %s",
             "restablecer-clave", cuil, _uid_sesion(request), sid)
    return _pagina_clave_temporal(request, nombre, cuil, "/admin#trabajadores", clave)


# ---------- ABM de administradores del propio sindicato ----------
# Antes solo plataforma podía dar de alta/ver los UsuarioSindicato de un
# sindicato (POST /plataforma/usuario, GET /plataforma/admins/{id}) -- un
# sindicato no tenía forma de listar ni sumar administradores propios sin
# pedírselo a plataforma. Alcance elegido a propósito (ver CLAUDE.md): alta
# con clave inicial, editar nombre, activar/desactivar. Desde 2026-11-06
# también restablecer la clave de un usuario del propio sindicato
# (`/admin/usuario/restablecer-clave`, transitoria y de un solo uso); la de
# quien trabaja en más de un sindicato sigue siendo solo de plataforma.

def _volver_a_au(sub: str, err: str = "", ok: str = "") -> RedirectResponse:
    """Vuelve a "Áreas y Usuarios", a la SUB-PESTAÑA de la que se salió.

    Antes cada ruta armaba su propio RedirectResponse a
    "/admin?err=...#administradores", y el panel abría SIEMPRE en la
    sub-pestaña "Áreas". Un alta o una edición de usuario terminaba en la
    otra pantalla, con el formulario reseteado: saliera bien o mal, se veía
    igual que si el botón no hubiera hecho nada. Y los carteles de error de
    usuarios estaban escritos en el sub-panel de áreas, así que aparecían
    arriba del formulario equivocado.

    `sub` es "usuarios" o "areas", y la plantilla lo lee para abrir esa.
    `ok` es el aviso de que salió bien: sin él, el éxito y el fracaso
    silencioso son indistinguibles para el que aprieta el botón.
    """
    params = [f"err={err}"] if err else ([f"ok={ok}"] if ok else [])
    params.append(f"sub={sub}")
    return RedirectResponse("/admin?" + "&".join(params) + "#administradores",
                            status_code=303)



@app.post("/admin/usuario")
def admin_usuario_alta(request: Request, usuario: str = Form(...), nombre: str = Form(""),
                        clave_inicial: str = Form(""), rol: str = Form("area"),
                        area_id: str = Form(""), seccional_id: str = Form(""),
                        agregar: list[str] = Form(default=[]),
                        bloquear: list[str] = Form(default=[]), mail: str = Form("")):
    """sindicato_id sale de la sesión, nunca de un campo del form -- un
    admin no puede darse de alta a sí mismo en otro sindicato.

    `rol` se pide EXPLÍCITO y su default es "area", no "super": si el campo
    llegara a faltar, el usuario nace SIN poder en vez de con todo. Antes
    de las Áreas todo usuario nacía omnipotente, que es lo que este default
    corrige.

    La clave es de la PERSONA, no del sindicato (`CuentaPanel`): si ese CUIL
    ya trabaja en el panel de otro sindicato, entra con la clave que ya
    tiene y la de este formulario no se pide ni se usa -- si se usara, el
    admin de un gremio le fijaría la clave con la que la persona entra al
    panel de otro. El aviso de vuelta (`ok=usuariocuenta`) lo dice."""
    sid = exigir_sindicato(request)
    cuit = _norm_cuil(usuario)
    ya_tiene_clave = bool(len(cuit) == 11 and (c := db.cuenta_panel(cuit)) and c.clave_hash)
    if len(cuit) != 11 or (not clave_inicial and not ya_tiene_clave):
        return _volver_a_au("usuarios", err="datos")
    # El mail es opcional (con él la persona puede entrar con Google), pero si
    # viene tiene que ser un mail: se mira antes de escribir nada.
    mail = (mail or "").strip()
    if mail and not correo.destino_valido(mail):
        return _volver_a_au("usuarios", err="mail")
    # El usuario ES el CUIL de la persona: nace acá, con su verificador.
    if _cuil_mal(cuit):
        return _volver_a_au("usuarios", err="cuilusuario")
    es_super = (rol == "super")
    es_admin_local = (rol == "seccional")
    # Otorgar Super Admin es del administrador general y de nadie más: si un
    # admin local pudiera, se fabricaría un usuario sin techo y el alcance
    # local dejaría de significar algo.
    if es_super:
        _exigir_super_admin(request)
    with db.get_session() as s:
        area = _id_propio(s, Area, area_id, sid)
        seccional = _id_propio(s, Seccional, seccional_id, sid)
        area_seccional = s.get(Area, area).seccional_id if area else None
    # Un usuario de área SIN área no puede hacer nada: se crearía mudo y sin
    # que nada lo explique. Se rechaza con un aviso en vez de dejarlo pasar.
    # Un id de otro sindicato cae acá también: _id_propio lo devuelve None.
    if not es_super and not es_admin_local and not area:
        return _volver_a_au("usuarios", err="sinarea")
    # Un administrador de seccional SIN seccional sería un admin sin
    # alcance: no administra nada y nadie entiende por qué.
    if es_admin_local and not seccional:
        return _volver_a_au("usuarios", err="sinseccional")
    # El área y el usuario tienen que ser de la MISMA seccional. "Legales de
    # Rosario" con alcance Córdoba es un usuario que nadie sabe qué ve.
    if area and seccional and area_seccional != seccional:
        return _volver_a_au("usuarios", err="areaajena")
    if area and not seccional:
        seccional = area_seccional      # la seccional la fija el área
    # Nadie crea usuarios fuera de su alcance.
    if not es_super:
        _exigir_alcance_seccional(request, seccional)
    with db.get_session() as s:
        if s.exec(select(UsuarioSindicato).where(
                UsuarioSindicato.sindicato_id == sid, UsuarioSindicato.usuario == cuit)).first():
            return _volver_a_au("usuarios", err="usuarioexiste")
        u = UsuarioSindicato(
            sindicato_id=sid, usuario=cuit, nombre=nombre,
            # Hoy el login ES el CUIL, pero se guardan por separado: si
            # mañana se habilita entrar con mail, `usuario` cambia y la
            # identidad de la persona sigue en pie.
            cuil=cuit,
            # Va a la cuenta de la persona solo si todavía no tiene una
            # (db._mover_clave_a_la_cuenta); la fila queda sin clave.
            clave_hash="" if ya_tiene_clave else auth.hashear_clave(clave_inicial),
            debe_cambiar_clave=True,
            es_super_admin=es_super,
            es_admin_seccional=es_admin_local,
            # Ni un Super Admin ni un admin de seccional cuelgan de un área:
            # los dos tienen todo lo contratado, así que un área lo único
            # que haría es mentir en la pantalla.
            area_id=None if (es_super or es_admin_local) else area,
            seccional_id=seccional,
        )
        s.add(u); s.commit(); s.refresh(u)
        nuevo_id = u.id
    # El vínculo con el padrón se resuelve POR CUIL, no con un buscador: el
    # padrón puede tener miles de filas y un <select> con todas sería
    # impracticable. Si ese CUIL está empadronado en este sindicato, el
    # usuario queda vinculado y la fila del padrón marcada como empleado;
    # si no está, se crea igual -- trabajar en el gremio sin estar afiliado
    # a él es un caso real.
    db.sincronizar_empleado(nuevo_id)
    # El mail es de la CUENTA de la persona: solo se guarda si no tenía uno, así
    # un sindicato no le cambia el mail con que entra al panel de otro.
    db.guardar_mail_panel(cuit, mail, solo_si_vacio=True)
    if not es_super and not es_admin_local:
        db.set_permisos_usuario(nuevo_id, _secciones_que_puede_dar(request, agregar),
                                _secciones_que_puede_dar(request, bloquear), sid)
    return _volver_a_au("usuarios", ok="usuariocuenta" if ya_tiene_clave else "usuario")


@app.post("/admin/usuario/restablecer-clave")
def admin_usuario_restablecer_clave(request: Request, id: int = Form(...)):
    """El Super Admin le pone una clave TRANSITORIA nueva a un usuario de SU
    sindicato (2026-11-06): se genera al azar, se muestra una sola vez en la
    respuesta de este POST y el próximo ingreso obliga a elegir una propia
    (`CuentaPanel.debe_cambiar_clave`). Es la salida para quien olvidó su
    clave sin pasar por plataforma.

    Reglas, todas por aislamiento:
    - Solo el administrador general: un admin de seccional no resetea a nadie
      (podría quedarse con la cuenta de alguien de arriba).
    - Solo si la persona tiene un usuario ACTIVO en este sindicato (el id
      viaja en el form: uno de otro sindicato se trata como inexistente).
    - Nunca a sí mismo: para eso está «Cambiar mi clave» en Tu cuenta, que
      pide la actual.
    - Nunca a quien también trabaja en otro sindicato: la clave es UNA por
      persona (CuentaPanel), y quien la fijara entraría al panel del otro
      gremio con ella. Ese caso lo resuelve plataforma.
    - Quien todavía no tiene clave no pasa por acá: el alta ya se la pide."""
    sid = exigir_sindicato(request)
    _exigir_super_admin(request)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, id)
        if not u or u.sindicato_id != sid or not u.activo or not u.cuil:
            return _volver_a_au("usuarios")   # no existe: ni error ni "guardado"
        cuil, nombre, uid = u.cuil, u.nombre, u.id
    if uid == _uid_sesion(request):
        return _volver_a_au("usuarios", err="clavepropia")
    if db.trabaja_en_otro_sindicato(cuil, sid):
        return _volver_a_au("usuarios", err="clavecompartida")
    if not (c := db.cuenta_panel(cuil)) or not c.clave_hash:
        return _volver_a_au("usuarios", err="sinclave")
    clave = _clave_temporal_nueva()
    db.fijar_clave_panel(cuil, auth.hashear_clave(clave), debe_cambiar=True)
    log.info("panel: restablecer-clave del usuario %s por usuario %s del sindicato %s",
             uid, _uid_sesion(request), sid)
    return _pagina_clave_temporal(request, nombre or cuil, cuil,
                                  "/admin?sub=usuarios#administradores", clave, operador=True)


@app.get("/admin/usuario/padron")
def admin_usuario_padron(request: Request, cuil: str = ""):
    """Qué sabe el panel de ese CUIL antes de darle usuario (2026-10-17):
    si está en el padrón de ESTE sindicato (nombre y seccional, para
    autocompletar), si ya tiene usuario acá y si ya tiene clave del panel
    por otro sindicato (la clave inicial no se va a usar).

    Solo dice el nombre si la fila cae dentro del alcance de quien pregunta:
    un admin de seccional no lee el padrón de otra delegación por acá. Un
    CUIL que no está devuelve `en_padron: false` y nada más: el padrón de
    este sindicato no es consultable fuera de su pantalla."""
    sid = exigir_sindicato(request)
    cuil_n = _norm_cuil(cuil)
    if len(cuil_n) != 11:
        return {"en_padron": False, "valido": False}
    salida = {"en_padron": False, "valido": not _cuil_mal(cuil_n),
              "tiene_clave_panel": bool((c := db.cuenta_panel(cuil_n)) and c.clave_hash)}
    with db.get_session() as s:
        t = db._trabajador_por_cuil(s, sid, cuil_n)
        if not t:
            return salida
        salida["en_padron"] = True
        if not _en_alcance(_alcance_de(request), t.seccional_id):
            salida["fuera_alcance"] = True
            return salida
        persona = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil_n)).first()
        sec = s.get(Seccional, t.seccional_id) if t.seccional_id else None
        salida.update({
            "nombre": (persona.nombre if persona else "") or "",
            "seccional_id": t.seccional_id, "seccional": sec.nombre if sec else "",
            "ya_es_usuario": bool(s.exec(select(UsuarioSindicato).where(
                UsuarioSindicato.sindicato_id == sid, UsuarioSindicato.cuil == cuil_n)).first()),
        })
    return salida


@app.post("/admin/usuario/editar")
def admin_usuario_editar(request: Request, id: int = Form(...), nombre: str = Form(""),
                          rol: str = Form("area"), area_id: str = Form(""),
                          seccional_id: str = Form(""),
                          agregar: list[str] = Form(default=[]),
                          bloquear: list[str] = Form(default=[]), mail: str = Form("")):
    """Edita nombre, rol, área, seccional y los ajustes individuales. Si la
    cuenta de la persona no tenía mail y se carga uno, queda (no pisa el que ya
    tiene).

    No se puede degradar al último Super Admin activo, por el mismo motivo
    que no se lo puede desactivar: el sindicato quedaría sin nadie que pueda
    administrarlo y solo plataforma podría arreglarlo a mano.

    Un admin de seccional solo edita gente de SU seccional, y nunca a un
    Super Admin: si pudiera, le cambiaría el rol al de arriba y se quedaría
    con el sindicato."""
    sid = exigir_sindicato(request)
    quiere_super = (rol == "super")
    quiere_admin_local = (rol == "seccional")
    mail = (mail or "").strip()
    if mail and not correo.destino_valido(mail):
        return _volver_a_au("usuarios", err="mail")
    if quiere_super:
        _exigir_super_admin(request)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, id)
        if not u or u.sindicato_id != sid:
            return _volver_a_au("usuarios")   # no existe: ni error ni "guardado"
        # A un Super Admin solo lo toca otro Super Admin.
        if u.es_super_admin:
            _exigir_super_admin(request)
        else:
            _exigir_alcance_seccional(request, u.seccional_id)
        if u.es_super_admin and not quiere_super and db.contar_super_admins(sid, excluyendo=id) == 0:
            return _volver_a_au("usuarios", err="ultimoadmin")
        # Los ids viajan en el form (son <select>), así que se valida que
        # sean de ESTE sindicato: uno ajeno mandado a mano no entra.
        area = _id_propio(s, Area, area_id, sid)
        seccional = _id_propio(s, Seccional, seccional_id, sid)
        area_seccional = s.get(Area, area).seccional_id if area else None
        if not quiere_super and not quiere_admin_local and not area:
            return _volver_a_au("usuarios", err="sinarea")
        if quiere_admin_local and not seccional:
            return _volver_a_au("usuarios", err="sinseccional")
        if area and seccional and area_seccional != seccional:
            return _volver_a_au("usuarios", err="areaajena")
        if area and not seccional:
            seccional = area_seccional
        # Tampoco se puede mandar a alguien a una seccional que no alcanzo:
        # sería sacárselo de encima al de al lado.
        if not quiere_super:
            _exigir_alcance_seccional(request, seccional)
        u.nombre = nombre
        u.es_super_admin = quiere_super
        u.es_admin_seccional = quiere_admin_local
        u.area_id = None if (quiere_super or quiere_admin_local) else area
        u.seccional_id = seccional
        s.add(u); s.commit()
        cuil_editado = u.cuil
    db.sincronizar_empleado(id)
    if cuil_editado:
        db.guardar_mail_panel(cuil_editado, mail, solo_si_vacio=True)
    # Un administrador (general o local) no lleva ajustes individuales: los
    # suyos se borran para que no reaparezcan si mañana lo degradan a
    # usuario de área.
    sin_ajustes = quiere_super or quiere_admin_local
    db.set_permisos_usuario(
        id,
        [] if sin_ajustes else _secciones_que_puede_dar(request, agregar),
        [] if sin_ajustes else _secciones_que_puede_dar(request, bloquear), sid)
    return _volver_a_au("usuarios", ok="usuario")


@app.post("/admin/usuario/baja")
def admin_usuario_baja(request: Request, id: int = Form(...)):
    """Baja lógica -- bloqueada si es el último SUPER ADMIN activo del
    sindicato (si no, un sindicato podría quedarse sin nadie que pueda
    entrar a administrar, y solo plataforma podría reactivarlo a mano).

    Contar usuarios activos a secas ya no alcanza: un sindicato puede tener
    diez usuarios de área y un solo Super Admin, y "queda más de uno
    activo" habría dejado desactivar justamente al único que administra."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, id)
        if not u or u.sindicato_id != sid:
            return _volver_a_au("usuarios")   # no existe: ni error ni "guardado"
        if u.es_super_admin:
            _exigir_super_admin(request)
        else:
            _exigir_alcance_seccional(request, u.seccional_id)
        if u.activo and u.es_super_admin and db.contar_super_admins(sid, excluyendo=id) == 0:
            return _volver_a_au("usuarios", err="ultimoadmin")
        u.activo = False
        s.add(u); s.commit()
    # Dar de baja al empleado le saca la marca a su fila del padrón, pero
    # solo si no queda otro usuario activo apuntando a la misma persona.
    db.sincronizar_empleado(id)
    return _volver_a_au("usuarios", ok="usuario")


@app.post("/admin/usuario/alta-logica")
def admin_usuario_reactivar(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        u = s.get(UsuarioSindicato, id)
        if u and u.sindicato_id == sid:
            if u.es_super_admin:
                _exigir_super_admin(request)
            else:
                _exigir_alcance_seccional(request, u.seccional_id)
            u.activo = True
            s.add(u); s.commit()
    db.sincronizar_empleado(id)
    return _volver_a_au("usuarios", ok="usuario")


# ---------- Áreas del sindicato (Super Admin) ----------

def _ids_int(valores) -> list:
    """Lista de ids enteros, descartando lo que no lo sea. Los <select> y los
    checkbox viajan como texto y se pueden escribir a mano; quien recibe
    esta lista ya filtra por sindicato, así que acá alcanza con sanear el
    tipo."""
    salida = []
    for v in (valores or []):
        try:
            salida.append(int(v))
        except (TypeError, ValueError):
            continue
    return salida


def _exigir_responder_tramite(request: Request, tramite_id: int, sid: int) -> None:
    """403 si este usuario puede VER el trámite pero no responderlo.

    Pasa con el área que lo derivó: conserva lectura y pierde la escritura.
    Son dos permisos distintos desde que existe el pase, y confundirlos
    dejaría a dos áreas contestándole lo mismo al trabajador."""
    if not db.puede_responder_tramite(tramite_id, _uid_sesion(request), sid):
        raise HTTPException(403, "Este trámite lo tiene otra área. Vos podés verlo, no responderlo.")


def _exigir_alcance_tramite(request: Request, tramite_id: int, sid: int) -> None:
    """403 si el trámite es de otra área o de otra seccional.

    Filtrar el listado no alcanza: acá el id llega por la URL (el detalle) o
    por el form (la nota, el estado) y se puede escribir a mano. Esconder
    una fila de una tabla nunca fue un control de acceso."""
    if not db.puede_ver_tramite(tramite_id, _uid_sesion(request), sid):
        raise HTTPException(403, "Este trámite es de otra área.")


def _alcance_de(request: Request):
    """El alcance de seccionales de quien está en la sesión (ver
    db.alcance_seccional): None = todas, un set = esas, set() = ninguna."""
    return db.alcance_seccional(_uid_sesion(request))


def _uid_sesion(request: Request) -> int:
    return (sesion_actual(request, "sindicato") or {}).get("uid", 0)


def _en_alcance(alcance, seccional_id) -> bool:
    """None alcanza todo; un set alcanza solo lo que contiene. Una fila sin
    seccional NO la alcanza nadie salvo quien tiene alcance total -- es el
    lado seguro: un dato incompleto no puede terminar en más permisos."""
    return db.en_alcance(alcance, seccional_id)


def _exigir_alcance_seccional(request: Request, seccional_id) -> None:
    """403 si esa seccional está fuera del alcance de quien pide.

    Es el chequeo que convierte al Admin de Seccional en local: sin él
    tendría las mismas secciones que el Super Admin (que es a propósito) y
    además podría usarlas sobre cualquier delegación."""
    if not _en_alcance(_alcance_de(request), seccional_id):
        raise _sin_permiso("Esto es de otra seccional.")


def _seccional_en_alcance(request: Request, seccional_id):
    """La seccional en la que un usuario acotado puede CREAR algo (un
    afiliado, un formulario). Con alcance total devuelve lo que vino; con
    alcance a una seccional, vacío = la suya (no puede crear "sin
    seccional": nadie acotado lo alcanzaría) y otra = 403."""
    alcance = _alcance_de(request)
    if alcance is None:
        return seccional_id
    if not seccional_id and len(alcance) == 1:
        return next(iter(alcance))
    if not _en_alcance(alcance, seccional_id):
        raise _sin_permiso("Esto es de otra seccional.")
    return seccional_id


def _exigir_alcance_publicacion(request: Request, destino_seccionales) -> None:
    """403 si una noticia o un beneficio con esos destinos está fuera del
    alcance de quien quiere editarla o borrarla (db.publicacion_en_alcance)."""
    if not db.publicacion_en_alcance(destino_seccionales or [], _alcance_de(request)):
        raise _sin_permiso("Esa publicación es de otra seccional o de todo el sindicato.")


def _exigir_super_admin(request: Request) -> None:
    """Para lo que es del administrador general y de nadie más: crear o
    borrar seccionales, tildar `ve_todas`, y otorgar el rol de Super Admin.
    Los tres son escalada de privilegio si los pudiera hacer un admin local
    -- con `ve_todas` sobre su propia seccional se daría alcance total."""
    if not db.es_super_admin(_uid_sesion(request)):
        raise _sin_permiso(
            "Solo el administrador general del sindicato puede hacer esto.")


def _secciones_que_puede_dar(request: Request, secciones: list) -> list:
    """Recorta una lista de secciones a las que el que asigna YA tiene.

    Anti-escalada: nadie puede dar lo que no tiene. Hoy los dos
    administradores tienen todas las secciones contratadas, así que no
    recorta nada -- existe para que el día que un administrador quede
    acotado, el recorte ya esté puesto y no haya que acordarse."""
    propias = db.permisos_efectivos(_uid_sesion(request))
    return [x for x in (secciones or []) if x in propias]


def _id_propio(s, modelo, valor: str, sid: int):
    """int(valor) solo si esa fila existe y es de ESTE sindicato; si no, None.

    Los <select> de área y seccional viajan como campos del form, así que un
    id de otro sindicato se puede mandar a mano. Devolver None en vez de
    fallar es a propósito: el usuario queda sin área/seccional, que es el
    estado más restrictivo (ver db.alcance_seccional, que sin seccional no
    alcanza a nadie)."""
    if not valor:
        return None
    try:
        fila = s.get(modelo, int(valor))
    except (TypeError, ValueError):
        return None
    return fila.id if fila and fila.sindicato_id == sid else None


@app.post("/admin/area")
def admin_area_abm(request: Request, id: str = Form(""), nombre: str = Form(...),
                    seccional_id: str = Form(""), secciones: list[str] = Form(default=[])):
    """Alta/edición de un área con sus permisos en la misma operación: la
    pantalla los muestra juntos y separarlos obligaría a guardar dos veces.

    El área pertenece a UNA seccional (decisión N2), así que el alta la pide
    y la edición no la deja cambiar: mover un área de seccional le
    cambiaría el alcance a todos sus usuarios de golpe y en silencio. Para
    eso se desactiva y se crea la nueva donde corresponde.

    Las secciones se sanean dos veces y las dos hacen falta: acá se recortan
    a las que el que asigna YA TIENE (nadie da lo que no tiene), y en
    db.set_permisos_area se descarta lo inventado o lo de un módulo no
    contratado."""
    sid = exigir_sindicato(request)
    nombre = (nombre or "").strip()
    if not nombre:
        return _volver_a_au("areas", err="datosarea")
    secciones = _secciones_que_puede_dar(request, secciones)
    with db.get_session() as s:
        if id:
            area = s.get(Area, int(id))
            # El chequeo de sindicato no es decorativo: el id viaja en el
            # form y se puede escribir a mano.
            if not area or area.sindicato_id != sid:
                return _volver_a_au("areas")   # no existe: ni error ni "guardado"
            # Y el de alcance tampoco: sin él un admin local podría
            # renombrar y repermisar las áreas de otra delegación.
            _exigir_alcance_seccional(request, area.seccional_id)
            area.nombre = nombre
            s.add(area); s.commit()
            area_id = area.id
        else:
            destino = _id_propio(s, Seccional, seccional_id, sid)
            if not destino:
                return _volver_a_au("areas", err="datosarea")
            _exigir_alcance_seccional(request, destino)
            area = Area(sindicato_id=sid, seccional_id=destino, nombre=nombre)
            s.add(area); s.commit(); s.refresh(area)
            area_id = area.id
    db.set_permisos_area(area_id, secciones, sid)
    return _volver_a_au("areas", ok="area")


@app.post("/admin/area/estado")
def admin_area_estado(request: Request, id: int = Form(...), activo: str = Form("")):
    """Un área NO se borra, se desactiva: sus usuarios seguirían apuntando a
    un área inexistente. Desactivarla es además la forma de cortarle el
    acceso a todo un equipo de una, sin tocar usuario por usuario.

    El valor se compara contra una lista de afirmativos y NO con bool(): un
    string cualquiera es truthy en Python, así que `activo="no"` habría
    activado el área. Cualquier cosa que no sea un sí explícito desactiva,
    que es el lado seguro."""
    sid = exigir_sindicato(request)
    queda_activa = (activo or "").strip().lower() in ("1", "true", "on", "si", "sí")
    with db.get_session() as s:
        area = s.get(Area, id)
        if area and area.sindicato_id == sid:
            _exigir_alcance_seccional(request, area.seccional_id)
            area.activo = queda_activa
            s.add(area); s.commit()
    return _volver_a_au("areas", ok="area")


# ---------- ABM de conceptos ----------
CATEGORIAS_SINDICALES = ("", "convenio", "afiliacion")


@app.post("/admin/concepto")
def abm_concepto(
    request: Request,
    id: str = Form(""), codigo: str = Form(...), nombre: str = Form(...),
    tipo: str = Form(...), remunerativo: str = Form("no"),
    alias: str = Form(""), categoria_sindical: str = Form(""),
    cuit_empleador: str = Form(""), codigo_generico: str = Form(""),
):
    sid = exigir_sindicato(request)
    aliases = [a.strip() for a in alias.split(",") if a.strip()]
    if nombre not in aliases:
        aliases.append(nombre)
    es_remun = remunerativo == "si"
    categoria = categoria_sindical if categoria_sindical in CATEGORIAS_SINDICALES else ""
    # Texto sin dígitos ("abc") no es un campo vacío: se frena acá, antes de
    # que normalizar lo convierta en "concepto genérico" sin avisar.
    if (cuit_empleador or "").strip() and not _norm_cuil(cuit_empleador):
        return RedirectResponse("/admin?error=cuitconcepto#conceptos", status_code=303)
    cuit_empleador = _norm_cuil(cuit_empleador) or None
    codigo_gen = codigo_generico.strip() or None
    with db.get_session() as s:
        if id:  # edición — solo si el concepto es de este sindicato
            c = s.get(Concepto, int(id))
            if c and c.sindicato_id == sid:
                # El CUIT del empleador es opcional (vacío = concepto
                # genérico) y su verificador se exige solo si CAMBIÓ: un
                # concepto cargado antes puede traer uno que no lo cumple.
                if _cuit_mal(cuit_empleador, guardado=c.cuit_empleador, opcional=True):
                    return RedirectResponse("/admin?error=cuitconcepto#conceptos",
                                            status_code=303)
                c.codigo, c.nombre, c.tipo = codigo, nombre, tipo
                c.remunerativo, c.alias = es_remun, aliases
                c.categoria_sindical = categoria
                c.cuit_empleador, c.codigo_generico = cuit_empleador, codigo_gen
                c.pendiente_revision = False
                s.add(c)
        else:   # alta
            if _cuit_mal(cuit_empleador, opcional=True):
                return RedirectResponse("/admin?error=cuitconcepto#conceptos", status_code=303)
            s.add(Concepto(sindicato_id=sid, codigo=codigo, nombre=nombre, tipo=tipo,
                           remunerativo=es_remun, alias=aliases,
                           categoria_sindical=categoria,
                           cuit_empleador=cuit_empleador, codigo_generico=codigo_gen,
                           pendiente_revision=False))
        s.commit()
    return RedirectResponse("/admin#conceptos", status_code=303)


@app.post("/admin/concepto/borrar")
def borrar_concepto(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        c = s.get(Concepto, id)
        if c and c.sindicato_id == sid:
            s.delete(c)
            s.commit()
    return RedirectResponse("/admin#conceptos", status_code=303)


@app.post("/admin/concepto/confirmar")
def confirmar_concepto(request: Request, id: int = Form(...),
                       tipo: str = Form(""), remunerativo: str = Form("")):
    """Saca la marca "por revisar" de un concepto sin abrir el formulario de
    edición -- antes solo se podía limpiar como efecto secundario de editar
    y guardar (ver abm_concepto), lo cual no era evidente en la UI.

    Con `tipo` (y opcionalmente `remunerativo`), lo confirma además en ese
    rubro: es el botón "Confirmar como descuento" que aparece cuando los
    recibos leídos dicen otra cosa que el tipo con que se dio de alta (ver
    validador.clasificacion_vista)."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        c = s.get(Concepto, id)
        if c and c.sindicato_id == sid:
            # Confirmar un concepto pendiente es darlo de alta con el CUIT que
            # leyó la IA: si ese CUIT no cumple el módulo 11 no se confirma
            # (se corrige con Editar, que lo valida). PLAN_CUIT_MOD11.md, D2.
            if c.cuit_empleador and not cuit.es_valido(c.cuit_empleador):
                return RedirectResponse("/admin?error=cuitconfirmar#conceptos", status_code=303)
            if tipo in ("ingreso", "descuento"):
                c.tipo = tipo
            if remunerativo in ("si", "no"):
                c.remunerativo = remunerativo == "si"
            c.pendiente_revision = False
            s.add(c)
            s.commit()
    return RedirectResponse("/admin#conceptos", status_code=303)


@app.post("/admin/concepto/fusionar")
def fusionar_concepto(request: Request, id: int = Form(...), destino_id: int = Form(...)):
    """Un concepto provisorio resultó ser el mismo que uno ya existente: se
    pasa su descripción como alias del original y se borra el provisorio.
    Así el próximo recibo que traiga esa variante matchea con el original."""
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        origen = s.get(Concepto, id)
        destino = s.get(Concepto, destino_id)
        if not (origen and destino and origen.sindicato_id == sid
                and destino.sindicato_id == sid and origen.id != destino.id):
            return RedirectResponse("/admin#conceptos", status_code=303)

        # El nombre y los alias del provisorio pasan a ser alias del original.
        alias = list(destino.alias or [])
        for texto in [origen.nombre] + list(origen.alias or []):
            if texto and texto not in alias:
                alias.append(texto)
        destino.alias = alias
        s.add(destino)

        # Si alguna fórmula apuntaba al código provisorio, repuntarla al real:
        # si no, quedaría huérfana y no matchearía nunca (el mismo problema que
        # el target de texto libre).
        for f in s.exec(select(Formula).where(
                Formula.sindicato_id == sid, Formula.target == origen.codigo)).all():
            f.target = destino.codigo
            s.add(f)

        s.delete(origen)
        s.commit()
    return RedirectResponse("/admin#conceptos", status_code=303)


# ---------- Aportes de ley (jubilación, PAMI, obra social) ----------
@app.post("/admin/conceptos-universales")
def admin_conceptos_universales(request: Request):
    """Botón manual: carga los conceptos/fórmulas de jubilación, PAMI y obra
    social. Pensado para sindicatos dados de alta ANTES de que esto se
    autocargara solo — es idempotente, no duplica lo que ya esté."""
    sid = exigir_sindicato(request)
    agregados = db.crear_conceptos_universales(sid)
    estado = "ok" if agregados else "nada"
    return RedirectResponse(f"/admin?universales={estado}#formulas", status_code=303)


# ---------- ABM de fórmulas ----------
@app.post("/admin/formula")
def abm_formula(
    request: Request,
    id: str = Form(""), target: str = Form(...), descripcion: str = Form(...),
    expr: str = Form(...), tolerancia: float = Form(1.0),
    fecha_desde: str = Form(""), fecha_hasta: str = Form(""),
    sujeto_a_tope: bool = Form(False),
):
    sid = exigir_sindicato(request)
    fecha_desde = fecha_desde or None
    fecha_hasta = fecha_hasta or None
    # La expresión se prueba ACÁ, con valores de juguete. Antes se guardaba sin
    # mirarla: una fórmula mal escrita (coma decimal, un signo %, una variable
    # inventada) no fallaba al cargarla sino meses después, en la pantalla del
    # trabajador, la primera vez que llegaba un recibo con ese concepto -- y
    # ahí reventaba la verificación entera del recibo. Ver error_de_expresion.
    motivo = error_de_expresion(expr)
    if motivo:
        return RedirectResponse(
            f"/admin?error=formulaexpr&motivo={quote(motivo)}#formulas", status_code=303)
    with db.get_session() as s:
        # Ninguna fórmula del mismo target puede tener una vigencia que se
        # pise con otra (si no, un mismo período tendría dos fórmulas
        # candidatas y no habría forma determinística de elegir cuál aplica).
        otras = s.exec(select(Formula).where(
            Formula.sindicato_id == sid, Formula.target == target,
            Formula.id != (int(id) if id else -1))).all()
        for otra in otras:
            if rangos_se_superponen(fecha_desde, fecha_hasta, otra.fecha_desde, otra.fecha_hasta):
                return RedirectResponse(
                    f"/admin?error=superposicion&target={target}#formulas", status_code=303)
        if id:
            f = s.get(Formula, int(id))
            if f and f.sindicato_id == sid:
                f.target, f.descripcion, f.expr, f.tolerancia = target, descripcion, expr, tolerancia
                f.fecha_desde, f.fecha_hasta = fecha_desde, fecha_hasta
                f.sujeto_a_tope = sujeto_a_tope
                s.add(f)
        else:
            s.add(Formula(sindicato_id=sid, target=target, descripcion=descripcion,
                          expr=expr, tolerancia=tolerancia,
                          fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                          sujeto_a_tope=sujeto_a_tope))
        s.commit()
    # No bloquea: avisa. Una tolerancia alta deja pasar diferencias reales.
    if texto_tolerancia_alta(tolerancia):
        return RedirectResponse(f"/admin?tolalta={quote(texto_tolerancia_alta(tolerancia))}#formulas",
                                status_code=303)
    return RedirectResponse("/admin#formulas", status_code=303)


@app.post("/admin/formula/borrar")
def borrar_formula(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        f = s.get(Formula, id)
        if f and f.sindicato_id == sid:
            s.delete(f)
            s.commit()
    return RedirectResponse("/admin#formulas", status_code=303)


@app.post("/admin/noticia")
async def abm_noticia(
    request: Request,
    id: str = Form(""), titulo: str = Form(...), bajada: str = Form(""),
    texto_completo: str = Form(""), fecha_desde: str = Form(...), fecha_hasta: str = Form(...),
    imagen1: UploadFile = File(None), imagen2: UploadFile = File(None),
    destino_seccionales: list[str] = Form(default=[]),
    formulario_id: str = Form(""),
    on_top: str = Form(""),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "noticias")
    arriba = bool(on_top)
    formulario = _formulario_para_chat(sid, formulario_id, "trabajador")
    with db.get_session() as s:
        destinos = _destinos_de_publicacion(request, s, destino_seccionales, sid)
        if id:
            n = s.get(Noticia, int(id))
            if n and n.sindicato_id == sid:
                _exigir_alcance_publicacion(request, n.destino_seccionales)
                n.titulo, n.bajada, n.texto_completo = titulo, bajada, texto_completo
                n.fecha_desde, n.fecha_hasta = fecha_desde, fecha_hasta
                n.destino_seccionales = destinos
                n.formulario_id = formulario
                n.on_top = arriba
                if imagen1 and imagen1.filename:
                    datos, mime, _ = _leer_logo(imagen1, "publicacion")
                    if datos:
                        n.imagen1_datos, n.imagen1_mime = datos, mime
                        n.imagen1_norm = db.normalizada_o_none(datos)
                if imagen2 and imagen2.filename:
                    datos, mime, _ = _leer_logo(imagen2, "publicacion")
                    if datos:
                        n.imagen2_datos, n.imagen2_mime = datos, mime
                        n.imagen2_norm = db.normalizada_o_none(datos)
                s.add(n)
        else:
            imagen1_datos, imagen1_mime = None, ""
            if imagen1 and imagen1.filename:
                imagen1_datos, imagen1_mime, _ = _leer_logo(imagen1, "publicacion")
            imagen2_datos, imagen2_mime = None, ""
            if imagen2 and imagen2.filename:
                imagen2_datos, imagen2_mime, _ = _leer_logo(imagen2, "publicacion")
            s.add(Noticia(
                sindicato_id=sid, titulo=titulo, bajada=bajada, texto_completo=texto_completo,
                fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                creada=fechas.ahora_texto(),
                imagen1_datos=imagen1_datos, imagen1_mime=imagen1_mime,
                imagen2_datos=imagen2_datos, imagen2_mime=imagen2_mime,
                imagen1_norm=db.normalizada_o_none(imagen1_datos),
                imagen2_norm=db.normalizada_o_none(imagen2_datos),
                destino_seccionales=destinos, formulario_id=formulario,
                on_top=arriba,
            ))
        s.commit()
    return RedirectResponse("/admin#noticias", status_code=303)


@app.post("/admin/noticia/borrar")
def borrar_noticia(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "noticias")
    with db.get_session() as s:
        n = s.get(Noticia, id)
        if n and n.sindicato_id == sid:
            _exigir_alcance_publicacion(request, n.destino_seccionales)
            s.delete(n)
            s.commit()
    return RedirectResponse("/admin#noticias", status_code=303)


@app.post("/admin/beneficio")
async def abm_beneficio(
    request: Request,
    id: str = Form(""), rubro: str = Form(...), descripcion: str = Form(""),
    link: str = Form(""), fecha_desde: str = Form(...), fecha_hasta: str = Form(...),
    imagen: UploadFile = File(None), destino_seccionales: list[str] = Form(default=[]),
    formulario_id: str = Form(""),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "beneficios")
    formulario = _formulario_para_chat(sid, formulario_id, "trabajador")
    with db.get_session() as s:
        destinos = _destinos_de_publicacion(request, s, destino_seccionales, sid)
        if id:
            b = s.get(Beneficio, int(id))
            if b and b.sindicato_id == sid:
                _exigir_alcance_publicacion(request, b.destino_seccionales)
                b.rubro, b.descripcion, b.link = rubro, descripcion, link
                b.fecha_desde, b.fecha_hasta = fecha_desde, fecha_hasta
                b.destino_seccionales = destinos
                b.formulario_id = formulario
                if imagen and imagen.filename:
                    datos, mime, _ = _leer_logo(imagen, "publicacion")
                    if datos:
                        b.imagen_datos, b.imagen_mime = datos, mime
                        b.imagen_norm = db.normalizada_o_none(datos)
                s.add(b)
        else:
            imagen_datos, imagen_mime = None, ""
            if imagen and imagen.filename:
                imagen_datos, imagen_mime, _ = _leer_logo(imagen, "publicacion")
            s.add(Beneficio(
                sindicato_id=sid, rubro=rubro, descripcion=descripcion, link=link,
                fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                creada=fechas.ahora_texto(),
                imagen_datos=imagen_datos, imagen_mime=imagen_mime,
                imagen_norm=db.normalizada_o_none(imagen_datos),
                destino_seccionales=destinos, formulario_id=formulario,
            ))
        s.commit()
    return RedirectResponse("/admin#beneficios", status_code=303)


@app.post("/admin/beneficio/borrar")
def borrar_beneficio(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "beneficios")
    with db.get_session() as s:
        b = s.get(Beneficio, id)
        if b and b.sindicato_id == sid:
            _exigir_alcance_publicacion(request, b.destino_seccionales)
            s.delete(b)
            s.commit()
    return RedirectResponse("/admin#beneficios", status_code=303)


# ==================== Listas del sindicato (PLAN_LISTAS_VALIDACIONES.md, bloque 1) ====================
# Plantillas tipadas sobre una tabla genérica (D1); carga por CSV con ENSAYO
# y reemplazo entero (D5); pestaña propia con permiso `listas`. El parseo es
# puro (listas.py) y lo comparten el ensayo y la carga: lo que el ensayo
# muestra es exactamente lo que la carga escribe.

def _seccional_para_lista(request: Request, seccional_id: str) -> int | None:
    """La seccional de una lista, dentro del alcance de quien carga. Con
    alcance total, vacío = vale para todo el sindicato; un admin local solo
    puede cargar sobre las suyas y nunca una lista global."""
    alcance = _alcance_de(request)
    try:
        sec = int(seccional_id or 0) or None
    except ValueError:
        raise HTTPException(422, "Seccional inválida.")
    if not _en_alcance(alcance, sec):
        raise _sin_permiso("Esa lista es de otra seccional." if sec else
                           "Elegí tu seccional: una lista para todo el sindicato la carga el administrador general.")
    return sec


@app.get("/admin/listas")
def admin_listas(request: Request):
    sid = exigir_sindicato(request)
    alcance = _alcance_de(request)
    return {"listas": db.listas_del_sindicato(sid, alcance), "plantillas": listas_mod.resumen_plantillas(),
            "alcance": None if alcance is None else sorted(alcance)}


@app.post("/admin/lista/cargar")
async def admin_lista_cargar(request: Request, plantilla: str = Form(...), nombre: str = Form(""),
                             seccional_id: str = Form(""), confirmar: str = Form(""),
                             archivo: UploadFile = File(...)):
    """Sin `confirmar`, ENSAYO: parsea y cuenta, no escribe. Con `confirmar`,
    reemplaza la lista entera con las filas válidas (las que tienen error
    quedan afuera y se informan: el ensayo ya las mostró)."""
    sid = exigir_sindicato(request)
    if plantilla not in listas_mod.PLANTILLAS:
        raise HTTPException(422, "Plantilla desconocida.")
    sec = _seccional_para_lista(request, seccional_id)
    nombre = (nombre or "").strip()[:80] or listas_mod.PLANTILLAS[plantilla]["nombre"]
    contenido = await archivo.read()
    if len(contenido) > 5 * 1024 * 1024:
        raise HTTPException(422, "El archivo pasa de 5 MB.")
    r = listas_mod.parsear_csv(plantilla, contenido)
    resumen = {"plantilla": plantilla, "nombre": nombre, "seccional_id": sec, "archivo": archivo.filename or "",
               "total": r["total"], "validas": r["validas"], "con_error": r["con_error"], "errores": r["errores"],
               "muestra": [f["datos"] for f in r["filas"][:5]], "columnas": r["columnas"]}
    if not confirmar:
        return {"ensayo": True, **resumen}
    if not r["validas"]:
        raise HTTPException(422, "Ninguna fila es válida: no hay nada que cargar.")
    lista_id = db.reemplazar_lista(sid, plantilla, nombre, sec, r["columnas"], r["filas"],
                                   archivo.filename or "", db.quien_es_usuario_sindicato(_uid_sesion(request)))
    return {"ensayo": False, "id": lista_id, **resumen}


@app.post("/admin/lista/borrar")
def admin_lista_borrar(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    lista = db.lista_del_sindicato(sid, id)
    if not lista:
        raise HTTPException(404, "No existe esa lista.")
    _exigir_alcance_seccional(request, lista["seccional_id"])
    db.borrar_lista(sid, id)
    return RedirectResponse("/admin#listas", status_code=303)


@app.get("/admin/listas/modelo/{plantilla}.csv")
def admin_lista_modelo(request: Request, plantilla: str):
    exigir_sindicato(request)
    if plantilla not in listas_mod.PLANTILLAS:
        raise HTTPException(404, "Plantilla desconocida.")
    return BinResponse(listas_mod.csv_modelo(plantilla).encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="modelo-{plantilla}.csv"'})


@app.get("/admin/lista/{lista_id}")
def admin_lista_detalle(request: Request, lista_id: int):
    sid = exigir_sindicato(request)
    lista = db.lista_del_sindicato(sid, lista_id)
    if not lista:
        raise HTTPException(404, "No existe esa lista.")
    _exigir_alcance_seccional(request, lista["seccional_id"])
    return {**lista, "muestra": db.filas_de_lista(lista_id, limite=200)}


@app.get("/admin/lista/{lista_id}/datos.csv")
def admin_lista_datos_csv(request: Request, lista_id: int):
    """Lo cargado, tal cual quedó (normalizado), para revisarlo o corregirlo
    y volver a subirlo."""
    sid = exigir_sindicato(request)
    lista = db.lista_del_sindicato(sid, lista_id)
    if not lista:
        raise HTTPException(404, "No existe esa lista.")
    _exigir_alcance_seccional(request, lista["seccional_id"])
    import csv
    import io
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";", lineterminator="\n")
    claves = [c["clave"] for c in lista["columnas"]]
    w.writerow(claves)
    for fila in db.filas_de_lista(lista_id, limite=None):
        w.writerow([fila.get(k, "") for k in claves])
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "-", lista["nombre"]).strip("-") or lista["plantilla"]
    return BinResponse(("\ufeff" + salida.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="lista-{nombre}.csv"'})


@app.post("/admin/seccional")
def abm_seccional(
    request: Request,
    id: str = Form(""), nombre: str = Form(...), ve_todas: str = Form(""),
    calle: str = Form(""), numero: str = Form(""), piso_depto: str = Form(""),
    localidad: str = Form(""), provincia: str = Form(""), codigo_postal: str = Form(""),
    latitud: str = Form(""), longitud: str = Form(""), precision_geo: str = Form(""),
    telefono: str = Form(""), whatsapp: str = Form(""), mail: str = Form(""),
    horario_atencion: str = Form(""), responsable: str = Form(""),
):
    """`ve_todas` define el ALCANCE de los usuarios de esta seccional: con el
    check puesto, alcanzan a los trabajadores de todas las seccionales del
    sindicato (es lo que hace que Sede Central sea "central"). Llega como
    checkbox, así que su ausencia es False.

    CREAR una seccional es del administrador general y de nadie más -- el
    mapa de delegaciones del sindicato no lo dibuja una delegación. Y tocar
    `ve_todas` también: un admin local que pudiera tildarlo sobre su propia
    seccional se daría alcance sobre todo el sindicato de un clic, que es
    exactamente la escalada que el rol tiene que impedir. Editar el nombre y
    el domicilio de una seccional del propio alcance, en cambio, sí puede --
    y georreferenciarla entra por esa misma puerta: es editar la dirección.

    **La dirección es obligatoria y el globo tiene que estar en la puerta**
    (decisión de Sd, 2026-09-13): provincia, localidad, calle y altura, más
    una ubicación `exacta` o `manual` -- ver `geo.PRECISIONES_SECCIONAL` para
    por qué `aproximada` no alcanza. Antes se podía guardar sin ubicar; el
    resultado era que el afiliado tocaba "Cómo llegar" y el teléfono lo
    llevaba al centro de la ciudad.

    Lo que NO cambia es que ninguna API de terceros pueda bloquear el alta:
    si Georef y Nominatim no responden, el asistente abre el mapa igual y la
    seccional se ubica arrastrando el globo (queda `manual`).

    La validación está acá y también en el formulario, y tiene que estar en
    los dos lados: el botón deshabilitado se saltea con un POST armado a
    mano, y un formulario que deja mandar algo que el servidor rechaza es una
    pantalla que miente.
    """
    sid = exigir_sindicato(request)
    todas = bool(ve_todas)
    if not id:
        _exigir_super_admin(request)
    if not nombre.strip():
        return RedirectResponse("/admin?err=secsinnombre#seccionales", status_code=303)
    faltan = geo.faltan_campos(
        {"provincia": provincia, "localidad": localidad, "calle": calle, "numero": numero},
        geo.OBLIGATORIOS_SECCIONAL)
    if faltan:
        return RedirectResponse(
            "/admin?err=secdireccion&faltan=" + quote(", ".join(faltan))
            + "#seccionales", status_code=303)
    if not geo.ubicacion_precisa(precision_geo, latitud, longitud):
        return RedirectResponse("/admin?err=secsinubicar#seccionales", status_code=303)
    # `geo.campos_para_guardar` es el ÚNICO lugar que decide qué se escribe
    # en el bloque de domicilio -- acá, en el alta de trabajador, en la masiva
    # y en el perfil del afiliado. Si cada ruta armara lo suyo, el mismo
    # domicilio quedaría distinto según por dónde se cargó.
    domicilio = geo.campos_para_guardar(
        {"calle": calle, "numero": numero, "piso_depto": piso_depto,
         "localidad": localidad, "provincia": provincia, "codigo_postal": codigo_postal},
        precision_geo, latitud, longitud)
    contacto = {"telefono": telefono.strip()[:40], "whatsapp": whatsapp.strip()[:40],
                "mail": mail.strip()[:200], "horario_atencion": horario_atencion.strip()[:300],
                "responsable": "".join(ch for ch in responsable if unicodedata.category(ch) not in
                                       ("Cc", "Cf", "Cs", "Zl", "Zp")).strip()[:120]}
    with db.get_session() as s:
        if id:
            sec = s.get(Seccional, int(id))
            if sec and sec.sindicato_id == sid:
                _exigir_alcance_seccional(request, sec.id)
                if todas != sec.ve_todas:
                    _exigir_super_admin(request)
                sec.nombre, sec.ve_todas = nombre, todas
                for campo, valor in {**domicilio, **contacto}.items():
                    setattr(sec, campo, valor)
                s.add(sec)
        else:
            s.add(Seccional(sindicato_id=sid, nombre=nombre, ve_todas=todas,
                            **domicilio, **contacto))
        s.commit()
    return RedirectResponse("/admin#seccionales", status_code=303)


def _actor_geo(request: Request) -> str:
    """Con quién se cuenta el tope por hora de geocodificación (geo.permitir_a).

    El id del usuario del panel o el CUIL del afiliado, NUNCA la IP: en un
    gremio con wifi compartido la IP es la misma para todo el edificio, y un
    tope por IP castigaría a los cien que no hicieron nada."""
    return str(_uid_sesion(request) or _cuil_seguro(request) or "anonimo")


def _geocodificar(actor: str, provincia: str, localidad: str, calle: str, numero: str) -> dict:
    """El cuerpo compartido de los dos endpoints de geocodificación.

    Hay dos rutas (una de admin, otra del trabajador) y no una sola porque el
    proyecto separa los sistemas de los dos actores -- misma decisión que en
    Notificaciones y Trámites. Lo que NO se duplica es esto: el tope, el
    recorte de entrada y la llamada al servicio.
    """
    if not geo.permitir_a(actor):
        raise HTTPException(429, "Hiciste muchas búsquedas seguidas. Probá de nuevo en un rato.")
    return geo.normalizar_direccion(
        (provincia or "").strip()[:80], (localidad or "").strip()[:120],
        (calle or "").strip()[:200], (numero or "").strip()[:20])


@app.post("/admin/seccionales/geocodificar")
def admin_geocodificar(request: Request, cuerpo: dict = Body(default={})):
    """Convierte una dirección en candidatos ubicables, para el paso 2 del
    asistente. Sesión de admin + permiso de la sección Seccionales.

    Va por POST y con el cuerpo en JSON aunque sea una lectura: una dirección
    en la query string termina en el log de acceso de Render y en el historial
    del navegador, y el domicilio de una persona no tiene por qué quedar ahí.
    """
    exigir_sindicato(request)
    return _geocodificar(_actor_geo(request), cuerpo.get("provincia", ""),
                         cuerpo.get("localidad", ""), cuerpo.get("calle", ""),
                         cuerpo.get("numero", ""))


@app.get("/admin/seccionales/localidades")
def admin_localidades(request: Request, provincia: str = "", q: str = ""):
    """Sugerencias de localidad mientras se escribe. Esto SÍ va en vivo: es
    Georef, cuya política lo permite y que existe para esto. A Nominatim no
    se lo consulta tecla a tecla nunca."""
    exigir_sindicato(request)
    return {"localidades": geo.sugerir_localidades(provincia, q)}


@app.get("/admin/seccional/{seccional_id}/ficha")
def admin_seccional_ficha(request: Request, seccional_id: int):
    """La ficha de consulta de una seccional: domicilio, contacto, horario,
    ubicación y cuánta gente tiene.

    El 404 (y no un 403) para una seccional de otro sindicato es a propósito
    y sale solo: `db.seccional_del_sindicato` lleva el `sindicato_id` EN el
    WHERE, así que una seccional ajena no se encuentra. Un 403 confirmaría
    que ese id existe."""
    sid = exigir_sindicato(request)
    ficha = db.seccional_del_sindicato(sid, seccional_id)
    if not ficha:
        raise HTTPException(404, "No existe esa seccional.")
    ficha["afiliados"] = db.contar_afiliados_de_seccional(sid, seccional_id)
    ficha["etiqueta_precision"] = geo.ETIQUETAS_PRECISION.get(
        ficha["precision_geo"], "Sin ubicar")
    return ficha


@app.post("/admin/seccional/borrar")
def borrar_seccional(request: Request, id: int = Form(...)):
    """Al borrar una seccional, los trabajadores que la tenían asignada
    quedan sin seccional (es un dato opcional, no se bloquea el borrado).

    Solo el administrador general: borrar la seccional propia sería, para un
    admin local, borrarse el alcance a sí mismo y dejar a sus trabajadores
    sin seccional -- que desde el sistema de Áreas significa que ningún
    usuario de área los alcanza."""
    sid = exigir_sindicato(request)
    _exigir_super_admin(request)
    with db.get_session() as s:
        sec = s.get(Seccional, id)
        if sec and sec.sindicato_id == sid:
            trabajadores = s.exec(select(Trabajador).where(
                Trabajador.sindicato_id == sid, Trabajador.seccional_id == id)).all()
            for t in trabajadores:
                t.seccional_id = None
                s.add(t)
            # Lo que apuntaba a la seccional sigue el mismo criterio: los eventos
            # pasan a ser de todo el sindicato y las solicitudes de afiliación
            # quedan sin seccional (nada queda con una referencia colgada).
            for ev in s.exec(select(db.FiestaEvento).options(*db._sin_bytes(db.FiestaEvento)).where(
                    db.FiestaEvento.sindicato_id == sid, db.FiestaEvento.seccional_id == id)).all():
                ev.seccional_id = None
                s.add(ev)
            for sol in s.exec(select(db.SolicitudAfiliacion).where(
                    db.SolicitudAfiliacion.sindicato_id == sid, db.SolicitudAfiliacion.seccional_id == id)).all():
                sol.seccional_id = None
                s.add(sol)
            s.delete(sec)
            s.commit()
    return RedirectResponse("/admin#seccionales", status_code=303)


# ---------- Empleadores (CRUD de empresas del sindicato) ----------

@app.post("/admin/empleador")
def admin_empleador_alta(
    request: Request,
    id: str = Form(""), cuit: str = Form(...), razon_social: str = Form(""),
    domicilio: str = Form(""), telefono: str = Form(""),
    provincia: str = Form(""), mail: str = Form(""),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    cuit_norm = _norm_cuil(cuit)
    if len(cuit_norm) != 11:
        return RedirectResponse("/admin?error=cuit#empleadores", status_code=303)
    with db.get_session() as s:
        if id:
            e = s.get(Empleador, int(id))
            if e and e.sindicato_id == sid:
                # El CUIT NO se cambia desde una edición (E-IDENT-03), por lo
                # mismo que el CUIL del afiliado: une al empleador con su
                # cuenta, sus empleados, sus recibos y sus trámites. Si está
                # mal, se corrige con regularizar_cuit.py en todas las tablas.
                if _norm_cuil(cuit_norm) != _norm_cuil(e.cuit):   # `cuit` es el campo del formulario: tapa al módulo
                    return RedirectResponse("/admin?error=cuitfijo#empleadores", status_code=303)
                e.razon_social = razon_social.strip()
                mail_anterior = e.mail
                e.domicilio, e.telefono = domicilio, telefono
                e.provincia, e.mail = provincia, mail
                # `mail_padron` lo escribe SOLO esta ruta (la empresa edita su
                # contacto desde /api/empresa/perfil y no lo toca). Mismo
                # criterio que el afiliado: solo si el admin cambió el mail
                # del formulario, que llega precargado con el de contacto.
                # Salvo que la empresa ya tenga cuenta y este padrón no la
                # tuviera cargada cuando se registró: ese mail es el canal de
                # recuperación y no lo puede reescribir quien cargó el CUIT
                # a mano (db.padron_responde_por_empresa).
                if (mail or "").strip() != (mail_anterior or "").strip() \
                        and db.padron_responde_por_empresa(s, sid, e.cuit):
                    e.mail_padron = (mail or "").strip()[:200]
                s.add(e)
        else:
            # Un empleador NUEVO: su CUIT nace acá. Cualquier tipo -- un
            # monotributista con empleados tiene CUIT de persona.
            if _cuit_mal(cuit_norm):
                return RedirectResponse("/admin?error=cuit#empleadores", status_code=303)
            existe = s.exec(select(Empleador).where(
                Empleador.sindicato_id == sid, Empleador.cuit == cuit_norm)).first()
            if not existe:
                # Antes de crear la fila: si la empresa ya tiene cuenta con
                # clave, este padrón no responde por ella y su `mail_padron`
                # queda vacío (la fila propia sí se crea).
                responde = db.padron_responde_por_empresa(s, sid, cuit_norm)
                s.add(Empleador(sindicato_id=sid, cuit=cuit_norm,
                                 razon_social=razon_social.strip(), domicilio=domicilio,
                                 telefono=telefono, provincia=provincia, mail=mail,
                                 mail_padron=mail.strip()[:200] if responde else ""))
        s.commit()
    return RedirectResponse("/admin#empleadores", status_code=303)


@app.post("/admin/empleador/baja")
def admin_empleador_baja(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    with db.get_session() as s:
        e = s.get(Empleador, id)
        if e and e.sindicato_id == sid:
            e.activo = False
            s.add(e); s.commit()
    return RedirectResponse("/admin#empleadores", status_code=303)


@app.post("/admin/empleador/alta-logica")
def admin_empleador_reactivar(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    with db.get_session() as s:
        e = s.get(Empleador, id)
        if e and e.sindicato_id == sid:
            e.activo = True
            s.add(e); s.commit()
    return RedirectResponse("/admin#empleadores", status_code=303)


def _cuenta_de_empresa_del_sindicato(sid: int, cuit: str):
    """404 si el CUIT no está dado de alta como Empleador en ESTE sindicato.
    El empleador no tiene seccional: el alcance es el del sindicato, como
    en el resto de las rutas de Empleadores."""
    with db.get_session() as s:
        e = s.exec(select(Empleador).where(
            Empleador.sindicato_id == sid, Empleador.cuit == cuit)).first()
        if not e:
            raise HTTPException(404, "Ese CUIT no está cargado como empleador de este sindicato.")
        return e


@app.post("/admin/empleador/confirmar-identidad")
def admin_empleador_confirmar_identidad(request: Request, cuit: str = Form(...)):
    """Nivel 4 para la cuenta de una empresa (espejo de la del trabajador)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    numero = _norm_cuil(cuit)
    _cuenta_de_empresa_del_sindicato(sid, numero)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaEmpleador).where(CuentaEmpleador.cuit == numero)).first()
        if not cuenta or not cuenta.clave_hash:
            return RedirectResponse("/admin?err=sincuenta#empleadores", status_code=303)
        if not db.padron_responde_por_empresa(s, sid, numero):
            return RedirectResponse("/admin?err=cuentaajena#empleadores", status_code=303)
        db.subir_nivel(s, cuenta, "presencial")
        s.commit()
    log.info("panel: %s %s por usuario %s del sindicato %s",
             "confirmar-identidad-empresa", numero, _uid_sesion(request), sid)
    return RedirectResponse("/admin?ok=identidad#empleadores", status_code=303)


@app.post("/admin/empleador/restablecer-clave")
def admin_empleador_restablecer_clave(request: Request, cuit: str = Form(...)):
    """Clave temporal para la cuenta de una empresa (espejo de la del trabajador)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    numero = _norm_cuil(cuit)
    e = _cuenta_de_empresa_del_sindicato(sid, numero)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaEmpleador).where(CuentaEmpleador.cuit == numero)).first()
        if not cuenta or not cuenta.clave_hash:
            return RedirectResponse("/admin?err=sincuenta#empleadores", status_code=303)
        if not db.padron_responde_por_empresa(s, sid, numero):
            return RedirectResponse("/admin?err=cuentaajena#empleadores", status_code=303)
        clave = _clave_temporal_nueva()
        cuenta.clave_hash = auth.hashear_clave(clave)
        cuenta.clave_temporal = True
        # El ingreso con Google se corta junto con la clave (ver el espejo del
        # afiliado): se borran el vínculo y el mail declarado. El de contacto de
        # la empresa vive en cada alta por sindicato (`Empleador.mail`) y este
        # sindicato no toca las de los otros.
        cuenta.google_sub = ""
        cuenta.mail_declarado = ""
        cuenta.mail_declarado_confirmado = ""
        s.add(cuenta)
        s.commit()
    log.info("panel: %s %s por usuario %s del sindicato %s",
             "restablecer-clave-empresa", numero, _uid_sesion(request), sid)
    return _pagina_clave_temporal(request, e.razon_social or numero, numero,
                                  "/admin#empleadores", clave)


@app.post("/admin/empleador/importar-cuits")
def admin_empleador_importar(request: Request):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    invalidos = []
    agregados = db.importar_cuits_de_conceptos(sid, invalidos=invalidos)
    destino = f"/admin?importados={agregados}"
    if invalidos:
        destino += f"&cuitinvalidos={len(invalidos)}&cuitmuestra=" + quote(", ".join(invalidos[:10]))
    return RedirectResponse(destino + "#empleadores", status_code=303)


# ---------- Notificaciones (Fase 2 de Módulos + Notificaciones + Trámites) ----------
MAX_ADJUNTO_NOTIFICACION = 5 * 1024 * 1024  # 5 MB, pedido explícito del plan


def _adjunto_achicado(datos: bytes, mime: str, nombre: str):
    """Si el adjunto es una imagen, la achica (perfil `adjunto`) y la guarda
    como webp con el nombre cambiado a `.webp`; PDF, Word y demás pasan tal
    cual. Devuelve (datos, mime, nombre); ErrorImagen si la imagen no sirve."""
    import os
    if not (mime or "").startswith("image/"):
        return datos, mime, nombre
    r = _achicar_o_error(datos, "adjunto", nombre)
    return r["datos"], r["mime"], os.path.splitext(nombre)[0] + ".webp"


def _leer_adjunto_notificacion(archivo: UploadFile):
    """Lee el adjunto de una notificación (imagen, PDF o Word) y devuelve
    (datos, mime, nombre_original). None/"" si el tipo no es válido, si está
    vacío, o si supera MAX_ADJUNTO_NOTIFICACION."""
    import os
    ext = os.path.splitext(archivo.filename)[1].lower()
    mimes = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp", ".gif": "image/gif",
        ".pdf": "application/pdf", ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    if ext not in mimes:
        return None, "", ""
    datos = archivo.file.read()
    if not datos or len(datos) > MAX_ADJUNTO_NOTIFICACION:
        return None, "", ""
    return _adjunto_achicado(datos, mimes[ext], archivo.filename)


@app.post("/admin/notificacion/preview")
def notificacion_preview(request: Request, criterio: str = Form(...), valores: list[str] = Form(default=[])):
    """Solo cuenta cuántos trabajadores matchean -- no persiste nada. El
    admin lo usa para confirmar antes de mandar de verdad."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "notificaciones")
    # Con el usuario: el preview tiene que contar EXACTAMENTE lo que va a
    # salir. Si contara de más, el admin confirmaría un número y saldría
    # otro, y el error sería silencioso porque nadie los compara.
    cuils = db.resolver_destinatarios(sid, criterio, valores,
                                      usuario_id=_uid_sesion(request))
    return {"cantidad": len(cuils)}


@app.post("/admin/notificacion")
async def crear_notificacion(
    request: Request,
    remitente: str = Form(""), texto: str = Form(...),
    criterio: str = Form(...), valores: list[str] = Form(default=[]),
    adjunto: UploadFile = File(None), formulario_id: str = Form(""),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "notificaciones")
    ses = sesion_actual(request, "sindicato")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_adjunto_notificacion(adjunto)
        if not adjunto_datos:
            return RedirectResponse("/admin?error=adjunto#notificaciones", status_code=303)
    db.crear_notificacion(
        sid, ses.get("uid") or None, remitente, texto, criterio, valores,
        adjunto_datos=adjunto_datos, adjunto_mime=adjunto_mime, adjunto_nombre=adjunto_nombre,
        formulario_id=_formulario_para_chat(sid, formulario_id, "trabajador"),
    )
    return RedirectResponse("/admin#notificaciones", status_code=303)


@app.get("/admin/notificacion/{notificacion_id}/destinatarios")
def notificacion_ver_destinatarios(notificacion_id: int, request: Request):
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        n = s.get(Notificacion, notificacion_id)
        if not n or n.sindicato_id != sid:
            raise HTTPException(403, "No autorizado")
    return {"destinatarios": db.notificacion_destinatarios(
        notificacion_id, usuario_id=_uid_sesion(request))}


@app.get("/notificacion-adjunto/{notificacion_id}")
def servir_adjunto_notificacion(notificacion_id: int, request: Request):
    """El adjunto lo puede ver el admin del sindicato que la mandó, o un
    trabajador que sea destinatario real -- no es público como el logo."""
    with db.get_session() as s:
        n = s.get(Notificacion, notificacion_id)
        if not n or not n.adjunto_datos:
            raise HTTPException(404, "Sin adjunto")
        ses_sind = sesion_actual(request, "sindicato")
        ses_trab = sesion_actual(request, "trabajador")
        autorizado = False
        if ses_sind and ses_sind.get("sid") == n.sindicato_id:
            autorizado = True
        elif ses_trab:
            cuil = _cuil_seguro(request)
            if cuil and s.exec(select(NotificacionDestinatario).where(
                    NotificacionDestinatario.notificacion_id == notificacion_id,
                    NotificacionDestinatario.cuil == cuil)).first():
                autorizado = True
        if not autorizado:
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=n.adjunto_datos, media_type=n.adjunto_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{n.adjunto_nombre or "adjunto"}"'},
        )


@app.get("/api/mis-notificaciones")
def api_mis_notificaciones(request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return {"notificaciones": [], "no_leidas": 0}
    notifs = db.notificaciones_de_trabajador(cuil, sid)
    for n in notifs:
        n["texto_html"] = _texto_con_links(n["texto"])
    return {"notificaciones": notifs, "no_leidas": sum(1 for n in notifs if not n["leida_en"])}


@app.post("/api/notificacion/{notificacion_id}/leer")
def api_marcar_notificacion_leida(notificacion_id: int, request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    ok = db.marcar_notificacion_leida(notificacion_id, cuil)
    if not ok:
        raise HTTPException(404, "No sos destinatario de esta notificación")
    sid = sindicato_activo_trabajador(request)
    no_leidas = db.contar_notificaciones_no_leidas(cuil, sid) if sid else 0
    return {"ok": True, "no_leidas": no_leidas}


@app.post("/api/notificaciones/leer-todas")
def api_marcar_todas_notificaciones_leidas(request: Request):
    """Bandeja "Hilo" (2026-09-03): un solo toque deja todo leído."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return {"ok": True, "marcadas": 0, "no_leidas": 0}
    marcadas = db.marcar_todas_notificaciones_leidas(cuil, sid)
    return {"ok": True, "marcadas": marcadas, "no_leidas": db.contar_notificaciones_no_leidas(cuil, sid)}


# ---------- Notificaciones a empleadores (Fase 4 del plan de Empleadores) ----------
# Mismo patrón que las rutas de notificaciones al trabajador (arriba), sobre
# las tablas propias NotificacionEmpleador/NotificacionEmpleadorDestinatario.

@app.post("/admin/notificacion-empresa/preview")
def notificacion_empresa_preview(request: Request, criterio: str = Form(...), valores: list[str] = Form(default=[])):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    cuits = db.resolver_destinatarios_empleador(sid, criterio, valores)
    return {"cantidad": len(cuits)}


@app.post("/admin/notificacion-empresa")
async def crear_notificacion_empresa(
    request: Request,
    remitente: str = Form(""), texto: str = Form(...),
    criterio: str = Form(...), valores: list[str] = Form(default=[]),
    adjunto: UploadFile = File(None), formulario_id: str = Form(""),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    ses = sesion_actual(request, "sindicato")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_adjunto_notificacion(adjunto)
        if not adjunto_datos:
            return RedirectResponse("/admin?error=adjunto#empleadores", status_code=303)
    db.crear_notificacion_empleador(
        sid, ses.get("uid") or None, remitente, texto, criterio, valores,
        adjunto_datos=adjunto_datos, adjunto_mime=adjunto_mime, adjunto_nombre=adjunto_nombre,
        formulario_id=_formulario_para_chat(sid, formulario_id, "empresa"),
    )
    return RedirectResponse("/admin#empleadores", status_code=303)


@app.get("/admin/notificacion-empresa/{notificacion_empleador_id}/destinatarios")
def notificacion_empresa_ver_destinatarios(notificacion_empleador_id: int, request: Request):
    sid = exigir_sindicato(request)
    with db.get_session() as s:
        n = s.get(NotificacionEmpleador, notificacion_empleador_id)
        if not n or n.sindicato_id != sid:
            raise HTTPException(403, "No autorizado")
    return {"destinatarios": db.notificacion_empleador_destinatarios(notificacion_empleador_id)}


@app.get("/notificacion-empresa-adjunto/{notificacion_empleador_id}")
def servir_adjunto_notificacion_empresa(notificacion_empleador_id: int, request: Request):
    """El adjunto lo puede ver el admin del sindicato que la mandó, o un
    empleador que sea destinatario real -- no es público como el logo."""
    with db.get_session() as s:
        n = s.get(NotificacionEmpleador, notificacion_empleador_id)
        if not n or not n.adjunto_datos:
            raise HTTPException(404, "Sin adjunto")
        ses_sind = sesion_actual(request, "sindicato")
        ses_emp = sesion_actual(request, "empleador")
        autorizado = False
        if ses_sind and ses_sind.get("sid") == n.sindicato_id:
            autorizado = True
        elif ses_emp:
            cuit = _cuit_seguro(request)
            if cuit and s.exec(select(NotificacionEmpleadorDestinatario).where(
                    NotificacionEmpleadorDestinatario.notificacion_empleador_id == notificacion_empleador_id,
                    NotificacionEmpleadorDestinatario.cuit == cuit)).first():
                autorizado = True
        if not autorizado:
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=n.adjunto_datos, media_type=n.adjunto_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{n.adjunto_nombre or "adjunto"}"'},
        )


@app.get("/api/empresa/notificaciones")
def api_mis_notificaciones_empresa(request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_empleador(request)
    if not sid:
        return {"notificaciones": [], "no_leidas": 0}
    notifs = db.notificaciones_de_empleador(cuit, sid)
    for n in notifs:
        n["texto_html"] = _texto_con_links(n["texto"])
    return {"notificaciones": notifs, "no_leidas": sum(1 for n in notifs if not n["leida_en"])}


@app.post("/api/empresa/notificacion/{notificacion_empleador_id}/leer")
def api_marcar_notificacion_leida_empresa(notificacion_empleador_id: int, request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    ok = db.marcar_notificacion_leida_empleador(notificacion_empleador_id, cuit)
    if not ok:
        raise HTTPException(404, "No sos destinatario de esta notificación")
    sid = sindicato_activo_empleador(request)
    no_leidas = db.contar_notificaciones_no_leidas_empleador(cuit, sid) if sid else 0
    return {"ok": True, "no_leidas": no_leidas}


# ---------- Perfil del empleador (mirror del perfil de trabajador) ----------
@app.post("/api/empresa/perfil")
async def api_actualizar_perfil_empleador(request: Request, razon_social: str = Form(...),
                                           domicilio: str = Form(""), telefono: str = Form(""),
                                           provincia: str = Form(""), mail: str = Form("")):
    """La empresa edita su propio perfil -- todo menos el CUIT. Actualiza el
    alta del sindicato ACTIVO (Empleador es por sindicato, mismo criterio
    que actualizar_perfil_trabajador)."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    if not razon_social.strip():
        raise HTTPException(400, "La razón social no puede estar vacía.")
    sid = sindicato_activo_empleador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    if not db.actualizar_perfil_empleador(cuit, sid, razon_social, domicilio, telefono, provincia, mail):
        raise HTTPException(404, "No se encontró tu alta en este sindicato.")
    perfil = db.perfil_empleador(cuit, sid)
    return {"ok": True, "razon_social": perfil["razon_social"] if perfil else razon_social}


@app.post("/api/empresa/apariencia")
def api_apariencia_empresa(request: Request, tema: str = Form("")):
    """La empresa elige su modelo de diseño (PLAN_TEMAS.md, D2), como el
    afiliado en "Tu perfil". Se guarda en su CUENTA (CuentaEmpleador, una por
    CUIT): lo ve igual en cualquier aparato y en cualquier sindicato. Vacío
    vuelve al que el sindicato eligió para sus afiliados. Un modelo que no
    existe no se guarda."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    if not db.guardar_tema_persona(cuit, tema, "empresa"):
        raise HTTPException(400, "Ese modelo no existe.")
    return {"ok": True, "tema": temas.tema_valido(tema) or ""}


@app.post("/api/empresa/perfil/foto")
async def api_subir_foto_perfil_empresa(request: Request, foto: UploadFile = File(...)):
    """Foto de perfil, una por CUIT (no por sindicato). Mismo criterio que
    api_subir_foto_perfil: el achicado a baja resolución lo hace el cliente
    antes de subir, acá solo se valida tipo/tamaño."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    if (foto.content_type or "") not in MIMES_FOTO_PERFIL:
        raise HTTPException(400, "La foto tiene que ser JPEG, PNG o WEBP.")
    datos = await foto.read()
    if not datos:
        raise HTTPException(400, "Foto vacía.")
    r = _achicar_o_error(datos, "perfil", foto.filename or "")
    datos = r["datos"]
    if not db.guardar_foto_empleador(cuit, datos, r["mime"]):
        raise HTTPException(404, "No se encontró tu cuenta.")
    return {"ok": True}


@app.get("/perfil-empleador-foto/{cuit}")
def servir_foto_perfil_empleador(cuit: str, request: Request):
    """La ve la propia empresa dueña, o el admin de un sindicato donde ese
    CUIT esté dado de alta como Empleador (para el avatar en el chat de
    Trámites externos) -- no es pública como el logo del sindicato."""
    ses_emp = sesion_actual(request, "empleador")
    if ses_emp and _cuit_seguro(request) == cuit:
        pass
    else:
        ses_sind = sesion_actual(request, "sindicato")
        with db.get_session() as s:
            propio = ses_sind and s.exec(select(Empleador).where(
                Empleador.cuit == cuit, Empleador.sindicato_id == ses_sind.get("sid"))).first()
        if not propio:
            raise HTTPException(403, "No autorizado")
    foto = db.foto_empleador(cuit)
    if not foto:
        raise HTTPException(404, "Sin foto")
    return BinResponse(content=foto["datos"], media_type=foto["mime"],
                        headers={"Cache-Control": "no-cache"})


# ---------- Trámites (Fase 3 de Módulos + Notificaciones + Trámites) ----------
ARCHIVO_MIMES_TRAMITE = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
    ".pdf": "application/pdf", ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_ARCHIVO_TRAMITE = 10 * 1024 * 1024  # 10 MB
# Extensiones que son el mismo formato con otro nombre. "pdf,jpg" en un
# formulario rechazaba una foto .jpeg -- que es lo que generan muchos
# teléfonos -- porque la comparación era letra por letra (BACKLOG, brecha 3
# del 2026-10-16). Se aplica al comparar, nunca sobre lo guardado.
EXTENSIONES_EQUIVALENTES = {"jpg": "jpeg", "jpeg": "jpg", "tif": "tiff", "tiff": "tif", "htm": "html", "html": "htm"}


def extensiones_permitidas(lista: str) -> list:
    """«pdf, JPG» → ["pdf", "jpg", "jpeg"]: normalizadas, sin punto ni
    repetidas, y con la equivalente de cada una. Lista vacía = cualquiera."""
    salida = []
    for e in (lista or "").split(","):
        e = e.strip().lower().lstrip(".")
        if e:
            for x in (e, EXTENSIONES_EQUIVALENTES.get(e)):
                if x and x not in salida:
                    salida.append(x)
    return salida


def _leer_archivo_tramite(archivo: UploadFile):
    """Adjunto de una nota o de un campo tipo "archivo" -- mismo criterio de
    tipos/tamaño que _leer_adjunto_notificacion, tope más generoso porque
    acá puede ir un recibo escaneado o un comprobante."""
    import os
    ext = os.path.splitext(archivo.filename)[1].lower()
    if ext not in ARCHIVO_MIMES_TRAMITE:
        return None, "", ""
    datos = archivo.file.read()
    if not datos or len(datos) > MAX_ARCHIVO_TRAMITE:
        return None, "", ""
    return _adjunto_achicado(datos, ARCHIVO_MIMES_TRAMITE[ext], archivo.filename)


def _notificar_cambio_tramite(sid: int, cuil: str, numero: str, texto: str) -> None:
    """Las novedades de un trámite NO generan Notificacion (decisión de Sd
    2026-09-02): el aviso in-app viaja por el globo de Trámites (visto vs
    NULL). Este gancho quedó para el canal PUSH: si las claves VAPID están
    configuradas, el teléfono recibe la novedad; si no, no hace nada."""
    push.notificar_tramite(cuil, numero, texto)


TIPOS_DATO_TRAMITE = ("texto", "numero", "fecha", "archivo", "seleccion",
                       "opcion_unica", "multiple", "booleano", "separador",
                       validaciones_tramite.TIPO_CALCULADO)
ANCHOS_CAMPO_TRAMITE = ("completo", "mitad", "tercio")


def _campos_tramite_validos(campos_crudos: list, borrador: bool = False) -> list:
    """Normaliza y descarta campos mal formados que pudieran llegar de un
    request armado a mano -- misma lógica de saneo defensivo que ya usan
    _destinos_validos/_modulos_de para otros datos que vienen del cliente.
    "separador" es el único tipo_dato sin etiqueta obligatoria (es una raya
    visual, no junta respuesta).

    Dos pasadas: primero los campos, después sus validaciones, porque una de
    fuente `funcion` nombra a OTROS campos del formulario (la segunda clave
    por orden, `campo.<nombre>` en la fórmula) y hay que tener la lista
    entera para sanearla.

    En un `borrador` un campo sin etiqueta se conserva (es trabajo a medias
    que se va a terminar otro día); al publicar, se descarta como siempre."""
    validos = []
    for c in campos_crudos:
        if not isinstance(c, dict):
            continue
        if c.get("tipo_dato") not in TIPOS_DATO_TRAMITE:
            continue
        if c.get("tipo_dato") != "separador" and not str(c.get("etiqueta") or "").strip() and not borrador:
            continue

        def _entero(v):
            try:
                return int(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None

        validos.append({
            # id presente = campo que ya existe y se actualiza en el lugar
            # (db.editar_tipo_tramite sincroniza por id; borrar y recrear
            # rompía el FK de RespuestaTramite). Un id inventado no matchea
            # ningún campo del tipo y termina creando uno nuevo, inocuo.
            "id": _entero(c.get("id")),
            "etiqueta": str(c.get("etiqueta") or "").strip()[:200],
            "tipo_dato": c["tipo_dato"],
            "longitud_maxima": _entero(c.get("longitud_maxima")),
            "longitud_exacta": _entero(c.get("longitud_exacta")),
            "decimales": _entero(c.get("decimales")),
            "tipos_archivo_permitidos": str(c.get("tipos_archivo_permitidos") or "").strip()[:200],
            "opciones": str(c.get("opciones") or "").strip()[:500],
            "ancho": c.get("ancho") if c.get("ancho") in ANCHOS_CAMPO_TRAMITE else "completo",
            "obligatorio": bool(c.get("obligatorio", True)),
            "_validaciones_crudas": c.get("validaciones"),
        })
    for i, c in enumerate(validos):
        # Una validación mal formada no se guarda (se descarta acá, no
        # explota después en la pantalla del trabajador).
        c["validaciones"] = validaciones_tramite.validaciones_saneadas(
            c.pop("_validaciones_crudas"), c["tipo_dato"], campos=validos, indice=i)
    return validos


@app.post("/admin/tramite-tipo")
async def abm_tramite_tipo(
    request: Request,
    id: str = Form(""), titulo: str = Form(...), codigo: str = Form(...),
    activo: str = Form("si"), campos_json: str = Form(...),
    reglas_json: str = Form("[]"), requisitos_json: str = Form("[]"),
    area_destino_default_id: str = Form(""), seccional_id: str = Form(""),
    destinos_json: str = Form("{}"),
    permite_pase: str = Form(""), areas_pase: list[str] = Form(default=[]),
    accion: str = Form(""),
):
    """El formulario declara su RUTEO además de sus campos (decisiones N6 y
    N7): a qué área cae por defecto, el mapa seccional -> área, y si es
    global o de una seccional.

    `accion=borrador` (SDN, 2026-10-19) guarda el trabajo a medias: no exige
    campos ni área, conserva los campos sin etiqueta y deja el tipo inactivo
    con la marca `borrador`. Cualquier otra acción PUBLICA: exige todo y saca
    la marca."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    borrador = accion == "borrador"
    import json
    try:
        campos_crudos = json.loads(campos_json)
        assert isinstance(campos_crudos, list)
        reglas_crudas = json.loads(reglas_json or "[]")
        assert isinstance(reglas_crudas, list)
        requisitos_crudos = json.loads(requisitos_json or "[]")
        assert isinstance(requisitos_crudos, list)
        destinos_crudos = json.loads(destinos_json or "{}")
        assert isinstance(destinos_crudos, dict)
    except Exception:
        return RedirectResponse("/admin?error=campos#tramites", status_code=303)
    campos = _campos_tramite_validos(campos_crudos, borrador=borrador)
    if not campos and not borrador:
        return RedirectResponse("/admin?error=campos#tramites", status_code=303)
    reglas = validaciones_tramite.reglas_saneadas(reglas_crudas, campos)
    requisitos = validaciones_tramite.requisitos_saneados(requisitos_crudos, campos)
    with db.get_session() as s:
        destino_default = _id_propio(s, Area, area_destino_default_id, sid)
        del_seccional = _id_propio(s, Seccional, seccional_id, sid)
    # El destino por defecto es OBLIGATORIO: sin él, una seccional que nadie
    # mapeó dejaría trámites sin dueño y nadie los vería en ninguna bandeja.
    if not destino_default and not borrador:
        return RedirectResponse("/admin?error=sindestino#tramites", status_code=303)
    # Un admin local solo arma formularios DE su seccional (vacía = la suya;
    # un global lo arma solo el alcance total), y su destino y su mapa
    # tienen que caer dentro de su alcance. Bloque 3.
    del_seccional = _seccional_en_alcance(request, del_seccional)
    mapa = {}
    for k, v in destinos_crudos.items():
        try:
            mapa[int(k)] = int(v)
        except (TypeError, ValueError):
            continue    # "sin área": esa seccional cae al default
    if id:
        tipo = db.tipo_tramite_por_id(int(id))
        if not tipo or tipo["sindicato_id"] != sid:
            return RedirectResponse("/admin#tramites", status_code=303)
        # La seccional de un formulario no se edita (ver editar_tipo_tramite).
        # Un global (None) lo edita solo el alcance total: fail-closed.
        _exigir_alcance_seccional(request, tipo.get("seccional_id"))
        db.editar_tipo_tramite(int(id), sid, titulo, codigo, activo == "si" and not borrador,
                               campos, reglas, area_destino_default_id=destino_default,
                               permite_pase=bool(permite_pase), requisitos=requisitos,
                               borrador=borrador)
        db.set_destinos_tipo_tramite(int(id), mapa, sid)
        db.set_areas_de_pase(int(id), _ids_int(areas_pase), sid)
    else:
        nuevo_id = db.crear_tipo_tramite(sid, titulo, codigo, campos, reglas,
                                         area_destino_default_id=destino_default,
                                         seccional_id=del_seccional,
                                         permite_pase=bool(permite_pase),
                                         requisitos=requisitos, borrador=borrador)
        db.set_destinos_tipo_tramite(nuevo_id, mapa, sid)
        db.set_areas_de_pase(nuevo_id, _ids_int(areas_pase), sid)
    return RedirectResponse("/admin#tramites", status_code=303)


@app.post("/admin/tramite-tipo/probar")
async def probar_tramite_tipo(request: Request):
    """Banco de pruebas del constructor: evalúa datos de prueba contra las
    validaciones del formulario TAL CUAL está en pantalla (aunque no esté
    guardado). Ejecuta validaciones_tramite.evaluar_envio, la MISMA función
    del envío real -- si acá diera distinto que al recibir un trámite, el
    error sería silencioso porque nadie los compara (el criterio de
    resolver_destinatarios en Notificaciones). Sirve para los dos
    constructores (trabajador y empresa): la lógica es pura, no toca tablas,
    por eso alcanza con tener habilitado cualquiera de los dos módulos.

    Las validaciones de fuente `funcion` y los requisitos (bloque 3) se
    evalúan contra un CUIL DE PRUEBA que elige el admin (`cuil` en el
    cuerpo), con el padrón y las listas reales de SU sindicato
    (`db.contexto_validaciones`). Sin CUIL no se evalúan y la respuesta
    lo dice (`sin_contexto`), en vez de dar un verde que no vale."""
    sid = exigir_sindicato(request)
    if "tramites" not in _modulos_de(sid):
        _exigir_modulo(sid, "empleadores")
    cuerpo = await request.json()
    campos = _campos_tramite_validos(cuerpo.get("campos") or [])
    reglas = validaciones_tramite.reglas_saneadas(cuerpo.get("reglas") or [], campos)
    requisitos = validaciones_tramite.requisitos_saneados(cuerpo.get("requisitos") or [], campos)
    # Los campos todavía no tienen id (no están guardados): se usa el índice
    # como id, y el cliente referencia sus inputs de prueba igual.
    for i, c in enumerate(campos):
        c["id"] = i
    crudos = cuerpo.get("valores") or {}
    valores = {}
    for clave, valor in crudos.items() if isinstance(crudos, dict) else []:
        try:
            valores[int(clave)] = str(valor)
        except (TypeError, ValueError):
            continue
    cuil_prueba = _norm_cuil(str(cuerpo.get("cuil") or ""))
    contexto = None
    if len(cuil_prueba) == 11:
        contexto = db.contexto_validaciones(sid, cuil_prueba,
                                            {"campos": campos, "requisitos": requisitos}, valores)
    veredicto = validaciones_tramite.evaluar_envio(campos, reglas, valores, contexto, requisitos)
    veredicto["nombres"] = validaciones_tramite.nombres_de_campos(campos)
    veredicto["cuil"] = cuil_prueba if contexto else ""
    return veredicto


@app.post("/admin/tramite-tipo/nombres")
async def nombres_tramite_tipo(request: Request):
    """Los nombres con los que una fórmula nombra a cada campo del
    formulario tal cual está en pantalla (`campo.<nombre>`). Los arma el
    servidor y no el JS: es la misma función que después evalúa, y dos
    normalizaciones distintas serían un nombre que el constructor muestra y
    la fórmula no encuentra."""
    sid = exigir_sindicato(request)
    if "tramites" not in _modulos_de(sid):
        _exigir_modulo(sid, "empleadores")
    cuerpo = await request.json()
    campos = _campos_tramite_validos(cuerpo.get("campos") or [])
    return {"nombres": validaciones_tramite.nombres_de_campos(campos)}


@app.post("/admin/tramite-tipo/borrar")
def borrar_tramite_tipo(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    tipo = db.tipo_tramite_por_id(id)
    if not tipo or tipo["sindicato_id"] != sid:
        return RedirectResponse("/admin#tramites", status_code=303)
    # Un global o uno de otra seccional no lo borra un admin acotado (bloque 3).
    _exigir_alcance_seccional(request, tipo.get("seccional_id"))
    ok = db.borrar_tipo_tramite(id, sid)
    if not ok:
        return RedirectResponse("/admin?error=tramitesenviados#tramites", status_code=303)
    return RedirectResponse("/admin#tramites", status_code=303)


# ==================== Encuestas (SPRINT_ENCUESTAS.md, Fase 1) ====================
# El constructor. Crear y editar borradores: publicar, comunicar y leer los
# resultados son actos distintos y viven en fases posteriores.
def _preguntas_del_formulario(preguntas_json: str, modo: str):
    """(preguntas saneadas, mensaje de error). El saneo vive en encuestas.py,
    sin base ni request, así que es el MISMO para el alta, la edición y los
    tests -- mismo criterio que validaciones_tramite."""
    import json
    try:
        crudas = json.loads(preguntas_json or "[]")
        assert isinstance(crudas, list)
    except Exception:
        return [], "No se pudieron leer las preguntas."
    limpias, errores = encuestas.preguntas_saneadas(modo, crudas)
    return limpias, (errores[0] if errores else "")


@app.post("/admin/encuesta")
def abm_encuesta(
    request: Request,
    id: str = Form(""), titulo: str = Form(...), descripcion: str = Form(""),
    modo: str = Form(""), cortes: list[str] = Form(default=[]),
    fecha_desde: str = Form(""), fecha_hasta: str = Form(""),
    mostrar_resultados: str = Form(""), preguntas_json: str = Form("[]"),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    uid = _uid_sesion(request)
    if modo not in encuestas.MODOS:
        # Una encuesta NUEVA no nace nominal por no haber elegido nada
        # (auditoría G5-26): anónima o nominal es la decisión más delicada
        # y la pantalla ya la pide. En una edición con respuestas el campo
        # llega deshabilitado y editar_encuesta no toca el modo.
        if not id:
            return RedirectResponse(
                "/admin?error=encuesta&motivo=" + quote("Elegí si la encuesta es anónima o "
                                                        "nominal.") + "#encuestas",
                status_code=303)
        modo = encuestas.NOMINAL
    preguntas, error = _preguntas_del_formulario(preguntas_json, modo)
    if error:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(error)}#encuestas",
                                status_code=303)
    if fecha_desde and fecha_hasta and fecha_hasta < fecha_desde:
        return RedirectResponse(
            "/admin?error=encuesta&motivo=" + quote("La fecha de cierre no puede ser "
                                                    "anterior a la de apertura.") + "#encuestas",
            status_code=303)
    datos = {"titulo": titulo, "descripcion": descripcion, "modo": modo,
             "cortes": cortes, "fecha_desde": fecha_desde, "fecha_hasta": fecha_hasta,
             "mostrar_resultados": bool(mostrar_resultados)}
    if id:
        _exigir_alcance_encuesta(request, int(id), sid)
        r = db.editar_encuesta(int(id), sid, datos, preguntas, usuario_id=uid)
        if not r["ok"]:
            return RedirectResponse(
                f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas", status_code=303)
    else:
        # La seccional de quien la crea viaja con la encuesta: es lo que
        # después deja que cada seccional vea las suyas (N18).
        db.crear_encuesta(sid, uid, db.seccional_de_usuario(uid), datos, preguntas)
    return RedirectResponse("/admin#encuestas", status_code=303)


def _valores_sueltos(valores) -> list:
    """["a, b", "c"] -> ["a", "b", "c"]. Sin vacíos ni repetidos."""
    salida, vistos = [], set()
    for bruto in (valores or []):
        for parte in str(bruto).split(","):
            v = parte.strip()
            if v and v not in vistos:
                vistos.add(v)
                salida.append(v)
    return salida


@app.post("/admin/encuesta/publicar")
def publicar_encuesta(request: Request, id: int = Form(...), criterio: str = Form(...),
                      valores: list[str] = Form(default=[])):
    """Fija el padrón y abre la encuesta. Es irreversible: a partir de acá
    hay gente invitada y la lista no se recalcula (N10)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    # Los valores llegan como varios campos (una seccional por check) o como
    # un texto con comas (CUILs, CUITs): se aplana acá, así la pantalla usa
    # la forma que le quede mejor para cada criterio.
    r = db.publicar_encuesta(id, sid, criterio, _valores_sueltos(valores),
                             usuario_id=_uid_sesion(request))
    if not r["ok"]:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas",
                                status_code=303)
    # Vuelve pidiendo el paso de comunicación (N13): publicar una encuesta y
    # que nadie se entere de que existe es la falla más común y la más cara.
    return RedirectResponse(f"/admin?avisar={id}#encuestas", status_code=303)


@app.post("/admin/encuesta/cerrar")
def cerrar_encuesta(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    r = db.cerrar_encuesta(id, sid, usuario_id=_uid_sesion(request))
    if not r["ok"]:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas",
                                status_code=303)
    return RedirectResponse("/admin#encuestas", status_code=303)


@app.get("/admin/encuesta/destinatarios")
def encuesta_contar_destinatarios(request: Request, criterio: str = "todos",
                                  valores: list[str] = Query(default=[])):
    """Cuántos afiliados alcanza un criterio, para que el admin vea el
    número ANTES de publicar. Usa la misma función que el envío real, así
    que el número que confirmó es el que sale (mismo criterio que el
    preview de Notificaciones)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    cuils = db.resolver_destinatarios(sid, criterio, _valores_sueltos(valores),
                                      usuario_id=_uid_sesion(request))
    return {"cantidad": len(cuils)}


@app.post("/admin/encuesta/notificar")
def notificar_encuesta(request: Request, id: int = Form(...), texto: str = Form(...),
                       remitente: str = Form(""), tipo: str = Form("lanzamiento")):
    """El aviso va al padrón FIJADO de la encuesta, nunca a otro criterio
    (N13). El recordatorio, solo a los que todavía no respondieron."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    r = db.notificar_encuesta(id, sid, _uid_sesion(request), texto, remitente, tipo)
    if not r["ok"]:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas",
                                status_code=303)
    return RedirectResponse(f"/admin?aviso={r['cantidad']}#encuestas", status_code=303)


@app.post("/admin/encuesta/noticia")
def noticia_encuesta(request: Request, id: int = Form(...), titulo: str = Form(...),
                     bajada: str = Form(""), texto: str = Form("")):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    r = db.noticia_de_encuesta(id, sid, _uid_sesion(request), titulo, bajada, texto)
    if not r["ok"]:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas",
                                status_code=303)
    return RedirectResponse("/admin?noticia=ok#encuestas", status_code=303)


@app.get("/admin/encuesta/avisos")
def encuesta_avisos(request: Request, id: int):
    """Los borradores de los textos y el estado de los avisos ya mandados.

    Los textos los arma el servidor (encuestas.texto_aviso / texto_noticia),
    no el JS: el lanzamiento y el recordatorio tienen que decir lo mismo
    sobre el anonimato, y dos textos escritos en dos lugares se
    desincronizan solos -- mismo criterio que el disclaimer.
    """
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    e = db.encuesta_por_id(id, sid)
    if not e:
        raise HTTPException(404, "La encuesta no existe")
    pendientes = db.contar_pendientes_de_encuesta(id)
    return {
        "titulo": e["titulo"], "modo": e["modo"], "fecha_hasta": e["fecha_hasta"],
        "pendientes": pendientes,
        "recordatorios_hoy": db.recordatorios_de_hoy(id),
        "lanzamiento": encuestas.texto_aviso(e["titulo"], e["fecha_hasta"], e["modo"]),
        "recordatorio": encuestas.texto_aviso(e["titulo"], e["fecha_hasta"], e["modo"],
                                              encuestas.RECORDATORIO),
        "noticia": encuestas.texto_noticia(e["titulo"], e["fecha_hasta"], e["modo"]),
        "avisos": db.avisos_de_encuesta(id),
    }


def _exigir_alcance_encuesta(request: Request, encuesta_id: int, sid: int) -> None:
    """403 si esta encuesta está fuera del alcance de seccional de quien pide.

    Desde N18 la seccional VE la encuesta central para leer sus resultados
    recortados, así que esconder los botones ya no alcanza: sin este freno,
    un admin de seccional arma el POST a mano y edita, publica, cierra o
    borra la encuesta nacional. Mismo criterio que _exigir_alcance_tramite.
    """
    e = db.encuesta_por_id(encuesta_id, sid)
    # Que no exista (o sea de otro sindicato) NO se resuelve acá: lo contesta
    # la función de db con su mensaje, que vuelve al panel como un aviso y no
    # como un JSON de error en pantalla completa.
    if e and not db.encuesta_en_alcance(e["seccional_id"], _alcance_de(request)):
        raise HTTPException(403, "Esta encuesta es de sede central: la podés mirar, no tocar.")


@app.get("/admin/encuesta/{encuesta_id}/resultados", response_class=HTMLResponse)
def encuesta_resultados_pagina(request: Request, encuesta_id: int):
    """La pantalla del dashboard de UNA encuesta. Los datos no viajan acá:
    los pide el JS a /admin/encuesta/resultados, igual que el Panel
    Sindical. Sin sesión o sin módulo redirige, porque es una pantalla."""
    ses = sesion_actual(request, "sindicato")
    if not ses:
        return templates.TemplateResponse("admin_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})
    sid = ses.get("sid", 0)
    if not db.modulo_habilitado(sid, "encuestas") \
            or not db.tiene_permiso(ses.get("uid", 0), "encuestas_resultados"):
        return RedirectResponse("/admin", status_code=303)
    e = db.encuesta_por_id(encuesta_id, sid)
    if not e:
        return RedirectResponse("/admin#encuestas", status_code=303)
    marca = db.marca_sindicato(sid)
    return templates.TemplateResponse("encuesta_resultados.html", {
        "request": request, "sindicato": marca.get("nombre", ""),
        "marca": marca, "marca_plataforma": db.marca_plataforma(),
        # El modelo de diseño del operador, el mismo que en /admin.
        "apariencia": db.apariencia_de(sid, rol="panel", uid=ses.get("uid", 0)),
        "iniciales": _iniciales_sindicato(marca.get("nombre", "")),
        "encuesta_id": encuesta_id, "titulo_encuesta": e["titulo"],
        "encuestas_cortes": encuestas.CORTES,
        # "Esta semana" del indicador Ritmo se cuenta contra el hoy del
        # SERVIDOR (fechas.py), no contra el reloj del navegador.
        "hoy": fechas.hoy_texto(),
        "version": VERSION_ADMIN, "fecha_version": FECHA_VERSION,
    })


@app.get("/admin/encuesta/resultados")
def encuesta_resultados(request: Request, id: int,
                        seccional: list[str] = Query(default=[]),
                        provincia: list[str] = Query(default=[]),
                        empleador: list[str] = Query(default=[]),
                        desde: str = "", hasta: str = ""):
    """Los agregados del dashboard, con el umbral YA aplicado en el SQL.

    El recorte por seccional (N18) se le impone acá, del lado del servidor:
    el alcance sale de la sesión, nunca de un parámetro.
    """
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    r = resultados_encuesta.resultados(
        id, sid, {"seccional": seccional, "provincia": provincia, "empleador": empleador,
                  "desde": desde, "hasta": hasta},
        alcance=_alcance_de(request))
    if r is None:
        raise HTTPException(404, "La encuesta no existe")
    return r


@app.get("/admin/encuesta/cruce")
def encuesta_cruce(request: Request, id: int, pregunta: int, opcion: str,
                   seccional: list[str] = Query(default=[]),
                   provincia: list[str] = Query(default=[]),
                   empleador: list[str] = Query(default=[]),
                   desde: str = "", hasta: str = ""):
    """Dónde se concentra una opción: al tocarla en un gráfico, se abre.

    Contra los cortes siempre; contra otras preguntas SOLO en las nominales
    --eso exige saber que dos respuestas son de la misma persona, y en una
    anónima esa unión no existe a propósito. El umbral y el recorte por
    seccional (N18) se aplican igual que en el resto del dashboard.
    """
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    r = resultados_encuesta.cruce(
        id, sid, pregunta, opcion,
        {"seccional": seccional, "provincia": provincia, "empleador": empleador,
         "desde": desde, "hasta": hasta},
        alcance=_alcance_de(request))
    if r is None:
        raise HTTPException(404, "No existe esa encuesta, pregunta u opción")
    return r


@app.get("/admin/encuesta/evolucion")
def encuesta_evolucion(request: Request, id: int):
    """La misma pregunta a lo largo de las tomas sucesivas (N23). Vacío si la
    encuesta no tiene con qué compararse todavía."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    if not db.encuesta_por_id(id, sid):
        raise HTTPException(404, "La encuesta no existe")
    return resultados_encuesta.evolucion(id, sid, alcance=_alcance_de(request))


@app.get("/admin/encuesta/exportar")
def encuesta_exportar(request: Request, id: int,
                      seccional: list[str] = Query(default=[]),
                      provincia: list[str] = Query(default=[]),
                      empleador: list[str] = Query(default=[]),
                      desde: str = "", hasta: str = ""):
    """El CSV de la encuesta (N20), con los mismos filtros que el dashboard.

    En una NOMINAL, una fila por persona; en una ANÓNIMA, solo conteos con
    el umbral ya aplicado. Y CADA DESCARGA QUEDA REGISTRADA en el historial
    (quién, cuándo, qué y cuántas filas): si algún día se filtra una
    planilla, el historial es lo único que permite saber de dónde salió.
    """
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    r = resultados_encuesta.csv_de_encuesta(
        id, sid, {"seccional": seccional, "provincia": provincia, "empleador": empleador,
                  "desde": desde, "hasta": hasta},
        alcance=_alcance_de(request))
    if not r["ok"]:
        raise ErrorApp("E-ENCUESTA-02", r["error"])
    db.registrar_evento_encuesta(
        id, _uid_sesion(request), "descarga",
        f"CSV {r['tipo']} · {r['filas']} filas · {r['nombre']}")
    return BinResponse(
        content=r["contenido"].encode("utf-8"), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{r["nombre"]}"'})


@app.get("/admin/encuesta/disclaimer")
def encuesta_disclaimer(request: Request, modo: str = "nominal",
                        cortes: list[str] = Query(default=[])):
    """El texto que verá el afiliado, para la vista previa del constructor.

    La pantalla NO arma este texto: se lo pide al servidor, que lo genera
    con la misma función que usará el trabajador (encuestas.disclaimer).
    Es el mismo criterio que evaluar_envio() en Trámites -- una sola
    implementación --, y acá pesa más: el disclaimer es una promesa sobre
    qué se guarda, y una copia en JS que se desincronice haría que la
    pantalla prometa algo distinto de lo que el sistema cumple.
    """
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    if modo not in encuestas.MODOS:
        modo = encuestas.NOMINAL
    return {"lineas": encuestas.disclaimer(modo, cortes, db.umbral_encuestas())}


@app.post("/admin/encuesta/borrar")
def borrar_encuesta(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    _exigir_alcance_encuesta(request, id, sid)
    r = db.borrar_encuesta(id, sid)
    if not r["ok"]:
        return RedirectResponse(f"/admin?error=encuesta&motivo={quote(r['error'])}#encuestas",
                                status_code=303)
    return RedirectResponse("/admin#encuestas", status_code=303)


@app.post("/admin/encuesta/duplicar")
def duplicar_encuesta(request: Request, id: int = Form(...)):
    """Copia la estructura en un borrador nuevo (N23). Es la salida cuando
    una encuesta con respuestas quedó mal, y la forma de repetir la misma
    encuesta cada trimestre para comparar."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "encuestas")
    # Duplicar tampoco: la copia nacería con el linaje (origen_id) apuntando
    # a una encuesta de sede central y una segunda toma de la nacional
    # lanzada por una seccional es justo lo que N23 no quiere mezclar.
    _exigir_alcance_encuesta(request, id, sid)
    uid = _uid_sesion(request)
    nueva = db.duplicar_encuesta(id, sid, usuario_id=uid,
                                 seccional_id=db.seccional_de_usuario(uid))
    if not nueva:
        return RedirectResponse("/admin?error=encuesta&motivo=" +
                                quote("La encuesta no existe.") + "#encuestas", status_code=303)
    return RedirectResponse("/admin#encuestas", status_code=303)


@app.get("/admin/tramite/{tramite_id}")
def admin_ver_tramite(tramite_id: int, request: Request):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    # Con el usuario: el detalle informa si puede responder y a qué áreas
    # puede derivar. La pantalla los necesita a la vez -- sin saber si puede
    # escribir, el chat no sabe si mostrar el cajón de respuesta.
    detalle = db.tramite_detalle(tramite_id, usuario_id=_uid_sesion(request))
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    _exigir_alcance_tramite(request, tramite_id, sid)
    return detalle


@app.get("/admin/tramites/listado.csv")
def admin_tramites_listado_csv(request: Request, tipo_id: int = 0, estado: str = "", seccional_id: str = "",
                               q: str = "", expediente: str = "", grupo: str = ""):
    """Baja lo que la bandeja de Trámites tiene filtrado (2026-10-29, SDN:
    «ponés los filtros para todo el listado y con lo filtrado bajás a
    CSV»): los mismos filtros de la pantalla (formulario, estado o pastilla,
    seccional, nombre o CUIL, expediente) y, si hay un formulario elegido,
    una columna por pregunta. Dentro del alcance del operador
    (db.listado_tramites recorta por área y seccional en la consulta), y
    CADA DESCARGA QUEDA REGISTRADA (DescargaListado): nombres y documentos
    de familiares son dato sensible."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    if estado and estado not in db.ESTADOS_TRAMITE:
        raise HTTPException(400, "Estado desconocido")
    if grupo and grupo not in db.GRUPOS_TRAMITE:
        raise HTTPException(400, "Grupo desconocido")
    try:
        sec = int(seccional_id) if seccional_id else None
    except ValueError:
        raise HTTPException(400, "Seccional inválida")
    alcance = _alcance_de(request)
    if sec and alcance is not None and sec not in alcance:
        raise HTTPException(403, "Esa seccional está fuera de tu alcance")
    datos = db.listado_tramites(sid, _uid_sesion(request), tipo_tramite_id=tipo_id or None, estado=estado,
                                seccional_id=sec, q=q[:120], expediente=expediente[:60], grupo=grupo)
    if datos is None:
        raise HTTPException(404, "Formulario no encontrado")
    import csv
    import io
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    con_tipo = bool(datos["tipo"])
    w.writerow(["Expediente"] + ([] if con_tipo else ["Formulario"])
               + ["Iniciado", "Actualizado", "Estado", "Apellido y nombre", "CUIL", "Seccional", "Área a cargo"]
               + datos["campos"])
    for f in datos["filas"]:
        w.writerow([f["expediente"]] + ([] if con_tipo else [f["formulario"]])
                   + [f["creado"], f["actualizado"], f["estado"], f["nombre"], f["cuil"], f["seccional"], f["area"]]
                   + [f["respuestas"][i] for i in datos["indices"]])
    filtros = " · ".join(x for x in (
        f"formulario {datos['tipo']['codigo']}" if con_tipo else "",
        f"estado {estado}" if estado else (f"grupo {grupo}" if grupo else ""),
        f"seccional {sec}" if sec else "", f"busca «{q.strip()}»" if q.strip() else "",
        f"expediente «{expediente.strip()}»" if expediente.strip() else "") if x) or "sin filtros"
    db.registrar_descarga_listado(sid, datos["tipo"]["id"] if con_tipo else None, _uid_sesion(request),
                                  filtros, len(datos["filas"]))
    codigo = f"-{db.sin_tildes(datos['tipo']['codigo']).lower().replace(' ', '-')}" if con_tipo else ""
    nombre = f"tramites{codigo}-{fechas.hoy_texto()}.csv"
    contenido = "\ufeff" + salida.getvalue()
    return BinResponse(contenido.encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/admin/tramites-nuevos-cantidad")
def admin_tramites_nuevos_cantidad(request: Request):
    """Para el polling del globo de "Ver trámites" en admin.html -- si el
    panel queda abierto y llega un trámite nuevo, el globo no se actualizaba
    hasta recargar (se calculaba solo al renderizar la página). Payload
    mínimo (un número), pensado para pedirse cada 30s sin peso real."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    # Con el usuario: el globo en vivo tiene que contar lo MISMO que la
    # bandeja, o mostraría un número que al abrir la pestaña no baja.
    return {"cantidad": db.contar_tramites_nuevos(sid, _uid_sesion(request))}


def _formulario_para_chat(sid: int, formulario_id: str, familia: str):
    """Sanea el formulario que el admin adjunta en un mensaje del chat: tiene
    que ser un tipo ACTIVO de SU sindicato (de la familia correcta), si no se
    descarta en silencio -- mismo criterio defensivo que _destinos_validos."""
    try:
        fid = int(formulario_id or 0)
    except (TypeError, ValueError):
        return None
    if not fid:
        return None
    tipo = (db.tipo_tramite_empleador_por_id(fid) if familia == "empresa"
            else db.tipo_tramite_por_id(fid))
    if not tipo or tipo["sindicato_id"] != sid or not tipo["activo"]:
        return None
    return fid


@app.post("/admin/tramite/{tramite_id}/pase")
def admin_pasar_tramite(tramite_id: int, request: Request,
                         area_destino_id: int = Form(...), motivo: str = Form("")):
    """Deriva el trámite a otra área de las que el formulario declara.

    Solo puede derivar quien puede RESPONDER: el área que lo tiene. La que
    ya lo derivó conserva lectura pero no vuelve a moverlo -- si no, dos
    áreas se lo pasarían de vuelta entre sí sin que nadie lo resuelva."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    detalle = db.tramite_detalle(tramite_id)
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    _exigir_alcance_tramite(request, tramite_id, sid)
    _exigir_responder_tramite(request, tramite_id, sid)
    if not db.pasar_tramite(tramite_id, area_destino_id, _uid_sesion(request), sid,
                            (motivo or "").strip()):
        raise HTTPException(400, "No se puede derivar este trámite a esa área.")
    return {"ok": True}


@app.post("/admin/tramite/{tramite_id}/nota")
async def admin_nota_tramite(tramite_id: int, request: Request, texto: str = Form(""),
                              adjunto: UploadFile = File(None),
                              formulario_id: str = Form(""), estado: str = Form("")):
    """Responder y cambiar el estado son UN SOLO ACTO (decisión N9).

    La ruta /admin/tramite/{id}/estado dejó de existir: no hay forma de
    mover el estado sin decirle algo al trabajador. Antes eran dos rutas y
    cada una escribía su línea en el chat, así que una sola respuesta del
    sindicato aparecía dos veces del lado del afiliado."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "tramites")
    detalle = db.tramite_detalle(tramite_id)
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    _exigir_alcance_tramite(request, tramite_id, sid)
    _exigir_responder_tramite(request, tramite_id, sid)
    if detalle["estado"] == "terminado":
        raise HTTPException(400, "Este trámite está terminado y no se puede modificar.")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_archivo_tramite(adjunto)
        if not adjunto_datos:
            raise HTTPException(400, "Adjunto inválido o supera el tamaño máximo (10 MB).")
    formulario = _formulario_para_chat(sid, formulario_id, "trabajador")
    if not texto.strip() and not adjunto_datos and not formulario:
        raise HTTPException(400, "La nota necesita texto, un adjunto o un formulario.")
    db.agregar_nota_tramite(tramite_id, "admin", texto, adjunto_datos, adjunto_mime,
                            adjunto_nombre, formulario_id=formulario,
                            estado_nuevo=estado)
    # El aviso también es UNO: si el estado se movió, se lo cuenta en el
    # mismo mensaje en vez de mandarle dos notificaciones por un solo acto.
    if formulario:
        aviso = 'Tu sindicato te mandó un formulario para iniciar.'
    elif estado and estado != detalle["estado"]:
        etiqueta = db.ESTADOS_TRAMITE_LABEL.get(estado, estado)
        aviso = f'Tu sindicato te respondió. Estado: {etiqueta}.'
    else:
        aviso = 'Tu sindicato te escribió en el chat.'
    _notificar_cambio_tramite(sid, detalle["cuil"], detalle["numero_expediente"], aviso)
    return {"ok": True}


@app.get("/tramite-respuesta-archivo/{respuesta_id}")
def servir_archivo_respuesta_tramite(respuesta_id: int, request: Request):
    with db.get_session() as s:
        r = s.get(RespuestaTramite, respuesta_id)
        if not r or not r.archivo_datos:
            raise HTTPException(404, "Sin archivo")
        tr = s.get(Tramite, r.tramite_id)
        if not _autorizado_para_tramite(request, tr):
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=r.archivo_datos, media_type=r.archivo_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{r.archivo_nombre or "archivo"}"'},
        )


@app.get("/tramite-nota-adjunto/{nota_id}")
def servir_adjunto_nota_tramite(nota_id: int, request: Request):
    with db.get_session() as s:
        n = s.get(NotaTramite, nota_id)
        if not n or not n.adjunto_datos:
            raise HTTPException(404, "Sin adjunto")
        tr = s.get(Tramite, n.tramite_id)
        if not _autorizado_para_tramite(request, tr):
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=n.adjunto_datos, media_type=n.adjunto_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{n.adjunto_nombre or "adjunto"}"'},
        )


def _autorizado_para_tramite(request: Request, tr) -> bool:
    if not tr:
        return False
    ses_sind = sesion_actual(request, "sindicato")
    if ses_sind and ses_sind.get("sid") == tr.sindicato_id:
        return True
    ses_trab = sesion_actual(request, "trabajador")
    if ses_trab:
        cuil = _cuil_seguro(request)
        if cuil and cuil == tr.cuil:
            return True
    return False


@app.get("/api/tramites/tipos")
def api_tipos_tramite(request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return {"tipos": []}
    # Los formularios GLOBALES más los de SU seccional (decisión N7). El
    # recorte va en la consulta: si se hiciera en el cliente, los
    # formularios de otras delegaciones viajarían igual en el JSON.
    tipos = db.tipos_tramite_del_sindicato(
        sid, solo_activos=True, seccional_id=db.seccional_de_trabajador(cuil, sid))
    # Cada campo extraído o calculado dice de dónde sale y si es un dato
    # propio de la persona: la app avisa qué pasa si lo corrige.
    for t in tipos:
        for c in t.get("campos") or []:
            desc = validaciones_tramite.descripcion_ingreso(c)
            if desc:
                c["ingreso"] = desc
    return {"tipos": tipos}


@app.get("/api/tramites/mios")
def api_mis_tramites(request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    return {"tramites": db.tramites_de_trabajador(cuil, sid) if sid else []}


@app.get("/api/tramite/{numero_expediente}")
def api_consultar_tramite(numero_expediente: str, request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    detalle = db.tramite_por_numero_expediente(numero_expediente.strip().upper())
    if not detalle or detalle["cuil"] != cuil:
        raise HTTPException(404, "No encontramos un trámite tuyo con ese número.")
    # abrir el detalle apaga la novedad de ESTE trámite en el globo
    db.marcar_tramite_visto(detalle["id"], cuil)
    return detalle


@app.get("/app/notificaciones", response_class=HTMLResponse)
def pantalla_notificaciones(request: Request):
    """Bandeja de notificaciones del trabajador (2026-09-02): reemplaza al
    modal de la portada por una página completa estilo casilla de correo --
    agrupadas por día, leídas/no leídas y filtros. Los datos los trae el
    mismo /api/mis-notificaciones de siempre."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        return RedirectResponse("/ingresar", status_code=303)
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return RedirectResponse("/ingresar", status_code=303)
    _exigir_modulo(sid, "notificaciones")
    marca = db.marca_sindicato(sid)
    return templates.TemplateResponse("notificaciones.html", {
        "request": request,
        "sindicato": marca["nombre"],
        "marca": marca,
        "marca_plataforma": db.marca_plataforma(),
        # El modelo de diseño de la persona (PLAN_TEMAS.md): es una pantalla
        # más de la app del afiliado y tiene que verse como /app.
        "apariencia": db.apariencia_de(sid, cuil),
        # "Hoy" y "Ayer" de la línea de tiempo los dice el servidor (hora de
        # Buenos Aires), no el reloj del teléfono.
        "hoy": fechas.hoy_texto(),
    })


# ---------- Web Push del trabajador (ver push.py) ----------
# La ruta /sw.js y el registro del service worker ya existían (PWA,
# main.service_worker + static/pwa.js): acá solo van la suscripción y la
# clave pública.

@app.get("/api/push/clave-publica")
def api_push_clave_publica():
    """Clave pública VAPID para suscribirse. Vacía = push apagado (sin
    claves configuradas): el cliente no ofrece nada."""
    return {"clave": push.VAPID_PUBLIC_KEY if push.habilitado() else ""}


@app.post("/api/push/suscribir")
async def api_push_suscribir(request: Request):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    cuerpo = await request.json()
    endpoint = str(cuerpo.get("endpoint") or "")[:1000]
    claves = cuerpo.get("keys") or {}
    if not endpoint or not claves.get("p256dh") or not claves.get("auth"):
        raise HTTPException(400, "Suscripción incompleta")
    db.guardar_suscripcion_push(cuil, endpoint,
                                str(claves["p256dh"])[:300], str(claves["auth"])[:300])
    return {"ok": True}


@app.post("/api/push/desuscribir")
async def api_push_desuscribir(request: Request):
    ses = sesion_actual(request, "trabajador")
    if not ses:
        raise HTTPException(403, "No autorizado")
    cuerpo = await request.json()
    db.borrar_suscripcion_push(str(cuerpo.get("endpoint") or ""))
    return {"ok": True}


@app.get("/api/tramites/novedades")
def api_novedades_tramites(request: Request):
    """Cantidad de trámites del trabajador con movimientos sin ver, para el
    globo de Trámites (reemplaza a las notificaciones de sistema)."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return {"cantidad": 0}
    return {"cantidad": db.contar_tramites_con_novedades(cuil, sid)}


@app.get("/api/empresa/tramites/novedades")
def api_novedades_tramites_empresa(request: Request):
    """Mirror para la empresa."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_empleador(request)
    if not sid:
        return {"cantidad": 0}
    return {"cantidad": db.contar_tramites_empleador_con_novedades(cuit, sid)}


# ---------- Consultas del trabajador sobre el convenio (bloque 3) ----------

@app.get("/app/convenio", response_class=HTMLResponse)
def pantalla_convenio(request: Request):
    """Consultas sobre el convenio. NO figura en el menú del trabajador: se
    llega solo con la URL directa (decisión de producto del piloto).

    Que no esté listada NO es control de acceso -- exige sesión de trabajador
    y el módulo, igual que cualquier otra pantalla. Lo no listado es para no
    ensuciar la navegación mientras el piloto se prueba, no para esconderla
    de nadie."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        return RedirectResponse("/ingresar", status_code=303)
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return RedirectResponse("/ingresar", status_code=303)
    _exigir_modulo(sid, "convenio")
    sind = None
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
    return templates.TemplateResponse("convenio.html", {
        "request": request,
        "sindicato": sind.nombre if sind else "",
        "marca": db.marca_sindicato(sid),
        "marca_plataforma": db.marca_plataforma(),   # lo pide el encabezado común
        "apariencia": db.apariencia_de(sid, cuil),   # el modelo de diseño de la persona
        # El estado vacío ofrece preguntar por un trámite: solo si existe.
        "tiene_tramites": db.modulo_habilitado(sid, "tramites"),
        "convenios": [c for c in db.convenios_del_sindicato(sid, solo_activos=True)
                      if c["fragmentos_vigentes"] > 0],
    })


@app.get("/api/convenio/convenios")
def api_convenios_del_trabajador(request: Request):
    """Los convenios que el trabajador puede consultar en su sindicato activo.

    El trabajador ELIGE cuál: no se infiere de su empleador ni su categoría,
    porque inferirlo mal y contestarle con el convenio equivocado es peor que
    no contestarle."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid or "convenio" not in _modulos_de(sid):
        return {"convenios": []}
    return {"convenios": [
        {"id": c["id"], "nombre": c["nombre"], "codigo": c["codigo"]}
        for c in db.convenios_del_sindicato(sid, solo_activos=True)
        if c["fragmentos_vigentes"] > 0]}


@app.post("/api/convenio/consultar")
async def api_consultar_convenio(request: Request):
    """Recibe la pregunta, busca y responde citando la fuente.

    Tarda unos segundos: la búsqueda vectorial son ~90 ms pero después hay
    una llamada al modelo. Es un request normal, a diferencia de la
    indexación."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "convenio")

    cuerpo = await request.json()
    pregunta = (cuerpo.get("pregunta") or "").strip()
    convenio_id = cuerpo.get("convenio_id")
    if not pregunta:
        raise HTTPException(400, "Escribí una pregunta.")
    if len(pregunta) > 500:
        raise HTTPException(400, "La pregunta es demasiado larga.")
    if not convenio_id:
        raise HTTPException(400, "Elegí un convenio.")

    # El convenio tiene que ser DE SU SINDICATO: el id viaja en el body y se
    # puede escribir a mano.
    with db.get_session() as s:
        c = s.get(Convenio, int(convenio_id))
        if not c or c.sindicato_id != sid or not c.activo:
            raise HTTPException(404, "Convenio no encontrado")

    return rag.responder(pregunta, sid, int(convenio_id), cuil=cuil)


@app.get("/api/encuestas")
def api_encuestas_del_trabajador(request: Request):
    """Las encuestas a las que este CUIL fue invitado. Una encuesta a la que
    no fue invitado no aparece ni existe para él."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "encuestas")
    return {"encuestas": db.encuestas_de_trabajador(cuil, sid)}


@app.get("/api/encuesta/{encuesta_id}/resultados")
def api_resultados_para_afiliado(encuesta_id: int, request: Request):
    """Los TOTALES GENERALES de una encuesta cerrada, si el admin lo tildó.

    Nunca los cortes (N12): es por ahí por donde se identifica gente, y el
    afiliado no tiene padrón ni filtros con los que contrastar. Tiene que
    estar en el padrón: los resultados de una encuesta a la que no lo
    invitaron no son asunto suyo.
    """
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "encuestas")
    if not db.esta_en_el_padron(encuesta_id, cuil, sid):
        raise HTTPException(403, "No autorizado")
    r = resultados_encuesta.totales_para_afiliado(encuesta_id, sid)
    if r is None:
        raise HTTPException(404, "Esta encuesta no publica resultados")
    return r


@app.post("/api/encuesta/{encuesta_id}")
async def api_responder_encuesta(encuesta_id: int, request: Request):
    """Responder. El cuerpo es {"respuestas": {pregunta_id: valor}}.

    Acá no se valida casi nada: TODO lo decide
    db.registrar_respuesta_encuesta, que chequea el padrón antes que las
    respuestas (es control de acceso, no validación), sanea contra las
    preguntas guardadas y escribe la urna y el padrón en una sola
    transacción. La ruta solo resuelve quién está pidiendo.
    """
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "encuestas")
    try:
        cuerpo = await request.json()
    except Exception:
        raise HTTPException(400, "Cuerpo inválido")
    r = db.registrar_respuesta_encuesta(encuesta_id, cuil, sid,
                                        (cuerpo or {}).get("respuestas") or {})
    if not r["ok"]:
        raise ErrorApp("E-ENCUESTA-01", r["error"])
    return {"ok": True}


@app.post("/api/tramite")
async def api_enviar_tramite(request: Request):
    """Los campos vienen con nombre dinámico (campo_{id} / archivo_{id}) según
    el formulario de CADA tipo de trámite, así que se lee el form crudo en
    vez de declarar parámetros fijos. Valida obligatorios/longitud/tipo de
    archivo server-side -- el formulario del cliente ya valida lo mismo,
    pero esto es lo que realmente decide qué se persiste."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "tramites")
    form = await request.form()
    try:
        tipo_tramite_id = int(form.get("tipo_tramite_id") or 0)
    except ValueError:
        raise HTTPException(400, "Tipo de trámite inválido")
    tipo = db.tipo_tramite_por_id(tipo_tramite_id)
    if not tipo or tipo["sindicato_id"] != sid or not tipo["activo"]:
        raise HTTPException(404, "Tipo de trámite inválido")
    # Un formulario DE OTRA SECCIONAL no se puede usar aunque se mande el id
    # a mano: que la lista no lo ofrezca no es un control, es una comodidad.
    if tipo.get("seccional_id") and \
            tipo["seccional_id"] != db.seccional_de_trabajador(cuil, sid):
        raise HTTPException(404, "Tipo de trámite inválido")

    errores = []
    respuestas = []
    valores_calculados = {}
    for campo in tipo["campos"]:
        if campo["tipo_dato"] == "separador":
            continue  # raya visual, no junta respuesta
        if campo["tipo_dato"] == validaciones_tramite.TIPO_CALCULADO:
            # Extraído o calculado: el servidor lo propone y el afiliado puede
            # corregirlo (SDN, 2026-10-18). Lo que mande el cliente entra a
            # `valores_calculados` y evaluar_envio decide (queda anotado para
            # quien evalúa; un dato propio se actualiza en su perfil).
            valores_calculados[campo["id"]] = str(form.get(f'campo_{campo["id"]}') or "").strip()[:500]
            continue
        if campo["tipo_dato"] == "booleano":
            # Un checkbox desmarcado ni siquiera viaja en el form -- "No" es
            # una respuesta válida en sí misma, no aplica el chequeo de
            # obligatorio genérico (una raya sin marcar no es "falta esto").
            marcado = bool(form.get(f'campo_{campo["id"]}'))
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": "Sí" if marcado else "No"})
            continue
        if campo["tipo_dato"] == "multiple":
            valores = [v.strip() for v in form.getlist(f'campo_{campo["id"]}') if str(v).strip()]
            if not valores:
                if campo["obligatorio"]:
                    errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
                continue
            opciones = [o.strip() for o in (campo.get("opciones") or "").split(",") if o.strip()]
            if opciones and any(v not in opciones for v in valores):
                errores.append(f'"{campo["etiqueta"]}": elegí solo entre las opciones permitidas.')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": ", ".join(valores)})
            continue
        if campo["tipo_dato"] == "archivo":
            archivo = form.get(f'archivo_{campo["id"]}')
            if archivo is None or not getattr(archivo, "filename", ""):
                if campo["obligatorio"]:
                    errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
                continue
            import os
            ext = os.path.splitext(archivo.filename)[1].lower().lstrip(".")
            permitidos = extensiones_permitidas(campo["tipos_archivo_permitidos"])
            if permitidos and ext not in permitidos:
                errores.append(f'"{campo["etiqueta"]}": el archivo tiene que ser {", ".join(permitidos)}.')
                continue
            datos = await archivo.read()
            if not datos or len(datos) > MAX_ARCHIVO_TRAMITE:
                errores.append(f'"{campo["etiqueta"]}": archivo vacío o supera los 10 MB.')
                continue
            mime = ARCHIVO_MIMES_TRAMITE.get(f".{ext}", archivo.content_type or "application/octet-stream")
            nombre_arch = archivo.filename
            try:
                datos, mime, nombre_arch = _adjunto_achicado(datos, mime, nombre_arch)
            except ErrorImagen as e:
                errores.append(f'"{campo["etiqueta"]}": {e.detail}')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "archivo_datos": datos,
                                "archivo_mime": mime, "archivo_nombre": nombre_arch})
            continue

        valor = str(form.get(f'campo_{campo["id"]}') or "").strip()
        if not valor:
            if campo["obligatorio"]:
                errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
            continue
        if campo["tipo_dato"] in ("seleccion", "opcion_unica"):
            opciones = [o.strip() for o in (campo.get("opciones") or "").split(",") if o.strip()]
            if opciones and valor not in opciones:
                errores.append(f'"{campo["etiqueta"]}": elegí una de las opciones permitidas.')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": valor})
            continue
        if campo["tipo_dato"] == "numero":
            try:
                float(valor.replace(",", "."))
            except ValueError:
                errores.append(f'"{campo["etiqueta"]}" tiene que ser un número.')
                continue
        if campo["longitud_exacta"] and len(valor) != campo["longitud_exacta"]:
            errores.append(f'"{campo["etiqueta"]}" tiene que tener exactamente {campo["longitud_exacta"]} caracteres.')
            continue
        if campo["longitud_maxima"] and len(valor) > campo["longitud_maxima"]:
            errores.append(f'"{campo["etiqueta"]}" supera el máximo de {campo["longitud_maxima"]} caracteres.')
            continue
        respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": valor})

    # Capa de validaciones del formulario (fija + consistencia + función):
    # corre SIEMPRE en el servidor aunque el cliente valide lo mismo en vivo
    # -- esto es lo que decide qué se persiste. "avisa" no frena: queda como
    # advertencia para el operador en el detalle del trámite. Las de fuente
    # `funcion` y los requisitos miran el padrón y las listas con el CUIL de
    # la SESIÓN (db.contexto_validaciones); un campo extraído o calculado se
    # guarda con lo que propuso el servidor, salvo que el afiliado lo haya
    # corregido (queda anotado en las advertencias del trámite).
    valores = {r["campo_tramite_id"]: r.get("valor_texto", "")
               for r in respuestas if "valor_texto" in r}
    valores.update(valores_calculados)
    contexto = db.contexto_validaciones(sid, cuil, tipo, valores)
    veredicto = validaciones_tramite.evaluar_envio(
        tipo["campos"], tipo.get("reglas_consistencia"), valores,
        contexto, tipo.get("requisitos"))
    errores += veredicto["errores"]

    if errores:
        return JSONResponse(status_code=422, content={
            "errores": errores, "errores_campos": veredicto["errores_campos"]})
    for cid, texto in veredicto["calculados"].items():
        respuestas.append({"campo_tramite_id": cid, "valor_texto": texto})
    # Un dato PROPIO de la persona (fecha de nacimiento, provincia,
    # localidad) que corrigió en el formulario se actualiza en su perfil: la
    # app se lo avisó antes de dejarla cambiarlo.
    for c in veredicto.get("corregidos") or []:
        if c.get("propio") and c.get("dato"):
            db.actualizar_dato_personal(cuil, c["dato"], c["escrito"])
    _intentos_en_vivo.pop((cuil, tipo_tramite_id), None)

    # Trámite encadenado: si el formulario se abrió desde el CHAT de otro
    # trámite, el nuevo queda vinculado. Solo vale un trámite DEL MISMO
    # trabajador en el mismo sindicato; cualquier otra cosa se ignora.
    origen_id = None
    try:
        candidato = int(form.get("origen_tramite_id") or 0)
    except ValueError:
        candidato = 0
    if candidato:
        origen = db.tramite_detalle(candidato)
        if origen and origen["sindicato_id"] == sid and origen["cuil"] == cuil:
            origen_id = candidato

    resultado = db.crear_tramite(sid, tipo_tramite_id, cuil, respuestas,
                                 advertencias=veredicto["advertencias"],
                                 origen_tramite_id=origen_id)
    if not resultado:
        raise HTTPException(400, "No se pudo crear el trámite.")
    return resultado


@app.get("/api/tramite/requisitos/{tipo_tramite_id}")
def api_tramite_requisitos(tipo_tramite_id: int, request: Request):
    """Al abrir el formulario (bloque 4 de PLAN_LISTAS_VALIDACIONES.md): si
    los requisitos del tipo no se cumplen para el afiliado de la SESIÓN,
    los mensajes en vez de los campos; y los calculados que ya se pueden
    completar (los que no dependen de una segunda clave). Misma puerta que
    el envío: sesión, módulo, tipo activo de su sindicato y seccional."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "tramites")
    tipo = _tipo_tramite_del_afiliado(tipo_tramite_id, sid, cuil)
    contexto = db.contexto_validaciones(sid, cuil, tipo, {})
    return validaciones_tramite.requisitos_al_abrir(tipo["campos"], tipo.get("requisitos"), contexto)


@app.post("/api/tramite/validar-campo")
async def api_tramite_validar_campo(request: Request):
    """Validación EN VIVO de un campo (D3): `{tipo_tramite_id, indice_campo,
    valor, valores}` → `{pasa, mensaje, calculados}`. Solo las funciones que
    el admin marcó "en vivo", y solo pasa / no pasa con su mensaje: nunca
    la fila ni el dato que se miró. **Diez intentos por sesión y formulario**
    (`EN_VIVO_MAX_INTENTOS`): después, 429 y el afiliado sigue hasta el
    envío, donde todo se evalúa igual. Es cortesía: el servidor decide al
    enviar."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "tramites")
    cuerpo = await request.json()
    try:
        tipo_id = int(cuerpo.get("tipo_tramite_id") or 0)
        indice = int(cuerpo.get("indice_campo"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Pedido inválido")
    tipo = _tipo_tramite_del_afiliado(tipo_id, sid, cuil)
    campos = tipo["campos"]
    if not (0 <= indice < len(campos)):
        raise HTTPException(400, "Pedido inválido")
    llave = (cuil, tipo_id)
    if _intentos_en_vivo.get(llave, 0) >= EN_VIVO_MAX_INTENTOS:
        raise HTTPException(429, "Ya probaste este dato muchas veces: completá el formulario y envialo, lo revisamos al recibirlo.")
    if len(_intentos_en_vivo) > 5000:
        _intentos_en_vivo.clear()
    _intentos_en_vivo[llave] = _intentos_en_vivo.get(llave, 0) + 1
    crudos = cuerpo.get("valores") or {}
    valores = {}
    for clave, valor in (crudos.items() if isinstance(crudos, dict) else []):
        try:
            i = int(clave)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(campos):
            valores[campos[i]["id"]] = str(valor or "")[:500]
    valores[campos[indice]["id"]] = str(cuerpo.get("valor") or "")[:500]
    contexto = db.contexto_validaciones(sid, cuil, tipo, valores)
    return validaciones_tramite.evaluar_campo_en_vivo(campos, indice, valores, contexto)


def _tipo_tramite_del_afiliado(tipo_tramite_id: int, sid: int, cuil: str) -> dict:
    """El tipo, si es activo de SU sindicato y de su seccional (o global);
    si no, 404 -- mismo criterio que api_enviar_tramite."""
    tipo = db.tipo_tramite_por_id(tipo_tramite_id)
    if not tipo or tipo["sindicato_id"] != sid or not tipo["activo"]:
        raise HTTPException(404, "Tipo de trámite inválido")
    if tipo.get("seccional_id") and tipo["seccional_id"] != db.seccional_de_trabajador(cuil, sid):
        raise HTTPException(404, "Tipo de trámite inválido")
    return tipo


@app.post("/api/tramite/{tramite_id}/nota")
async def api_nota_tramite_trabajador(tramite_id: int, request: Request, texto: str = Form(""),
                                       adjunto: UploadFile = File(None)):
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    detalle = db.tramite_detalle(tramite_id)
    if not detalle or detalle["cuil"] != cuil:
        raise HTTPException(404, "Trámite no encontrado")
    if detalle["estado"] == "terminado":
        raise HTTPException(400, "Este trámite está terminado y no se puede modificar.")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_archivo_tramite(adjunto)
        if not adjunto_datos:
            raise HTTPException(400, "Adjunto inválido o supera el tamaño máximo (10 MB).")
    if not texto.strip() and not adjunto_datos:
        raise HTTPException(400, "La nota necesita texto o un adjunto.")
    db.agregar_nota_tramite(tramite_id, "trabajador", texto, adjunto_datos, adjunto_mime, adjunto_nombre)
    return {"ok": True}


# ---------- Trámites externos a empleadores (Fase 5 del plan de Empleadores) ----------
# Mirror de la sección de Trámites de arriba (cuil -> cuit, "trabajador" ->
# "empresa") sobre las tablas propias Tipo/Campo/Tramite/Respuesta/Nota/Log
# "...Empleador". Reusa las constantes y helpers sin estado de la sección de
# trabajador (ARCHIVO_MIMES_TRAMITE, MAX_ARCHIVO_TRAMITE, _leer_archivo_tramite,
# _campos_tramite_validos, TIPOS_DATO_TRAMITE, ANCHOS_CAMPO_TRAMITE) -- son
# puramente de datos, no dependen de qué rol las llama.

def _notificar_cambio_tramite_empleador(sid: int, cuit: str, texto: str) -> None:
    """Mirror de _notificar_cambio_tramite: DESACTIVADA (el aviso viaja por
    el globo de Trámites de la empresa, ver visto_empresa_en)."""
    return None


def _autorizado_para_tramite_empleador(request: Request, tr) -> bool:
    if not tr:
        return False
    ses_sind = sesion_actual(request, "sindicato")
    if ses_sind and ses_sind.get("sid") == tr.sindicato_id:
        return True
    ses_emp = sesion_actual(request, "empleador")
    if ses_emp:
        cuit = _cuit_seguro(request)
        if cuit and cuit == tr.cuit:
            return True
    return False


@app.post("/admin/tramite-tipo-empresa")
async def abm_tramite_tipo_empresa(
    request: Request,
    id: str = Form(""), titulo: str = Form(...), codigo: str = Form(...),
    activo: str = Form("si"), campos_json: str = Form(...),
    reglas_json: str = Form("[]"),
):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    import json
    try:
        campos_crudos = json.loads(campos_json)
        assert isinstance(campos_crudos, list)
        reglas_crudas = json.loads(reglas_json or "[]")
        assert isinstance(reglas_crudas, list)
    except Exception:
        return RedirectResponse("/admin?error=campos#empleadores", status_code=303)
    campos = _campos_tramite_validos(campos_crudos)
    if not campos:
        return RedirectResponse("/admin?error=campos#empleadores", status_code=303)
    reglas = validaciones_tramite.reglas_saneadas(reglas_crudas, campos)
    if id:
        db.editar_tipo_tramite_empleador(int(id), sid, titulo, codigo, activo == "si", campos, reglas)
    else:
        db.crear_tipo_tramite_empleador(sid, titulo, codigo, campos, reglas)
    return RedirectResponse("/admin#empleadores", status_code=303)


@app.post("/admin/tramite-tipo-empresa/borrar")
def borrar_tramite_tipo_empresa(request: Request, id: int = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    ok = db.borrar_tipo_tramite_empleador(id, sid)
    if not ok:
        return RedirectResponse("/admin?error=tramitesenviados#empleadores", status_code=303)
    return RedirectResponse("/admin#empleadores", status_code=303)


@app.get("/admin/tramite-empresa/{tramite_id}")
def admin_ver_tramite_empresa(tramite_id: int, request: Request):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    detalle = db.tramite_empleador_detalle(tramite_id)
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    return detalle


@app.get("/admin/tramites-empresa-nuevos-cantidad")
def admin_tramites_empresa_nuevos_cantidad(request: Request):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    return {"cantidad": db.contar_tramites_empleador_nuevos(sid)}


@app.post("/admin/tramite-empresa/{tramite_id}/estado")
def admin_cambiar_estado_tramite_empresa(tramite_id: int, request: Request, estado: str = Form(...)):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    detalle = db.tramite_empleador_detalle(tramite_id)
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    if detalle["estado"] == "terminado":
        raise HTTPException(400, "Este trámite está terminado y no se puede modificar.")
    if not db.cambiar_estado_tramite_empleador(tramite_id, sid, estado):
        raise HTTPException(400, "Estado inválido")
    nuevo_label = db.ESTADOS_TRAMITE_LABEL.get(estado, estado)
    _notificar_cambio_tramite_empleador(sid, detalle["cuit"],
        f'Tu trámite {detalle["numero_expediente"]} cambió de estado: {nuevo_label}.')
    return {"ok": True}


@app.post("/admin/tramite-empresa/{tramite_id}/nota")
async def admin_nota_tramite_empresa(tramite_id: int, request: Request, texto: str = Form(""),
                                      adjunto: UploadFile = File(None),
                                      formulario_id: str = Form("")):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "empleadores")
    detalle = db.tramite_empleador_detalle(tramite_id)
    if not detalle or detalle["sindicato_id"] != sid:
        raise HTTPException(404, "Trámite no encontrado")
    if detalle["estado"] == "terminado":
        raise HTTPException(400, "Este trámite está terminado y no se puede modificar.")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_archivo_tramite(adjunto)
        if not adjunto_datos:
            raise HTTPException(400, "Adjunto inválido o supera el tamaño máximo (10 MB).")
    formulario = _formulario_para_chat(sid, formulario_id, "empresa")
    if not texto.strip() and not adjunto_datos and not formulario:
        raise HTTPException(400, "La nota necesita texto, un adjunto o un formulario.")
    db.agregar_nota_tramite_empleador(tramite_id, "admin", texto, adjunto_datos, adjunto_mime,
                                      adjunto_nombre, formulario_id=formulario)
    aviso = (f'Tu sindicato te mandó un formulario en tu trámite {detalle["numero_expediente"]}.'
             if formulario else
             f'Tu sindicato agregó una nota a tu trámite {detalle["numero_expediente"]}.')
    _notificar_cambio_tramite_empleador(sid, detalle["cuit"], aviso)
    return {"ok": True}


@app.get("/tramite-empresa-respuesta-archivo/{respuesta_id}")
def servir_archivo_respuesta_tramite_empresa(respuesta_id: int, request: Request):
    with db.get_session() as s:
        r = s.get(RespuestaTramiteEmpleador, respuesta_id)
        if not r or not r.archivo_datos:
            raise HTTPException(404, "Sin archivo")
        tr = s.get(TramiteEmpleador, r.tramite_id)
        if not _autorizado_para_tramite_empleador(request, tr):
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=r.archivo_datos, media_type=r.archivo_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{r.archivo_nombre or "archivo"}"'},
        )


@app.get("/tramite-empresa-nota-adjunto/{nota_id}")
def servir_adjunto_nota_tramite_empresa(nota_id: int, request: Request):
    with db.get_session() as s:
        n = s.get(NotaTramiteEmpleador, nota_id)
        if not n or not n.adjunto_datos:
            raise HTTPException(404, "Sin adjunto")
        tr = s.get(TramiteEmpleador, n.tramite_id)
        if not _autorizado_para_tramite_empleador(request, tr):
            raise HTTPException(403, "No autorizado")
        return BinResponse(
            content=n.adjunto_datos, media_type=n.adjunto_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{n.adjunto_nombre or "adjunto"}"'},
        )


@app.get("/api/empresa/tramites/tipos")
def api_tipos_tramite_empresa(request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_empleador(request)
    return {"tipos": db.tipos_tramite_empleador_del_sindicato(sid, solo_activos=True) if sid else []}


@app.get("/api/empresa/tramites/mios")
def api_mis_tramites_empresa(request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_empleador(request)
    return {"tramites": db.tramites_de_empresa(cuit, sid) if sid else []}


@app.get("/api/empresa/tramite/{numero_expediente}")
def api_consultar_tramite_empresa(numero_expediente: str, request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    detalle = db.tramite_empleador_por_numero_expediente(numero_expediente.strip().upper())
    if not detalle or detalle["cuit"] != cuit:
        raise HTTPException(404, "No encontramos un trámite tuyo con ese número.")
    db.marcar_tramite_empleador_visto(detalle["id"], cuit)
    return detalle


@app.post("/api/empresa/tramite")
async def api_enviar_tramite_empresa(request: Request):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_empleador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    _exigir_modulo(sid, "empleadores")
    form = await request.form()
    try:
        tipo_tramite_id = int(form.get("tipo_tramite_id") or 0)
    except ValueError:
        raise HTTPException(400, "Tipo de trámite inválido")
    tipo = db.tipo_tramite_empleador_por_id(tipo_tramite_id)
    if not tipo or tipo["sindicato_id"] != sid or not tipo["activo"]:
        raise HTTPException(404, "Tipo de trámite inválido")

    errores = []
    respuestas = []
    for campo in tipo["campos"]:
        if campo["tipo_dato"] == "separador":
            continue
        if campo["tipo_dato"] == "booleano":
            marcado = bool(form.get(f'campo_{campo["id"]}'))
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": "Sí" if marcado else "No"})
            continue
        if campo["tipo_dato"] == "multiple":
            valores = [v.strip() for v in form.getlist(f'campo_{campo["id"]}') if str(v).strip()]
            if not valores:
                if campo["obligatorio"]:
                    errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
                continue
            opciones = [o.strip() for o in (campo.get("opciones") or "").split(",") if o.strip()]
            if opciones and any(v not in opciones for v in valores):
                errores.append(f'"{campo["etiqueta"]}": elegí solo entre las opciones permitidas.')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": ", ".join(valores)})
            continue
        if campo["tipo_dato"] == "archivo":
            archivo = form.get(f'archivo_{campo["id"]}')
            if archivo is None or not getattr(archivo, "filename", ""):
                if campo["obligatorio"]:
                    errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
                continue
            import os
            ext = os.path.splitext(archivo.filename)[1].lower().lstrip(".")
            permitidos = extensiones_permitidas(campo["tipos_archivo_permitidos"])
            if permitidos and ext not in permitidos:
                errores.append(f'"{campo["etiqueta"]}": el archivo tiene que ser {", ".join(permitidos)}.')
                continue
            datos = await archivo.read()
            if not datos or len(datos) > MAX_ARCHIVO_TRAMITE:
                errores.append(f'"{campo["etiqueta"]}": archivo vacío o supera los 10 MB.')
                continue
            mime = ARCHIVO_MIMES_TRAMITE.get(f".{ext}", archivo.content_type or "application/octet-stream")
            nombre_arch = archivo.filename
            try:
                datos, mime, nombre_arch = _adjunto_achicado(datos, mime, nombre_arch)
            except ErrorImagen as e:
                errores.append(f'"{campo["etiqueta"]}": {e.detail}')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "archivo_datos": datos,
                                "archivo_mime": mime, "archivo_nombre": nombre_arch})
            continue

        valor = str(form.get(f'campo_{campo["id"]}') or "").strip()
        if not valor:
            if campo["obligatorio"]:
                errores.append(f'"{campo["etiqueta"]}" es obligatorio.')
            continue
        if campo["tipo_dato"] in ("seleccion", "opcion_unica"):
            opciones = [o.strip() for o in (campo.get("opciones") or "").split(",") if o.strip()]
            if opciones and valor not in opciones:
                errores.append(f'"{campo["etiqueta"]}": elegí una de las opciones permitidas.')
                continue
            respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": valor})
            continue
        if campo["tipo_dato"] == "numero":
            try:
                float(valor.replace(",", "."))
            except ValueError:
                errores.append(f'"{campo["etiqueta"]}" tiene que ser un número.')
                continue
        if campo["longitud_exacta"] and len(valor) != campo["longitud_exacta"]:
            errores.append(f'"{campo["etiqueta"]}" tiene que tener exactamente {campo["longitud_exacta"]} caracteres.')
            continue
        if campo["longitud_maxima"] and len(valor) > campo["longitud_maxima"]:
            errores.append(f'"{campo["etiqueta"]}" supera el máximo de {campo["longitud_maxima"]} caracteres.')
            continue
        respuestas.append({"campo_tramite_id": campo["id"], "valor_texto": valor})

    # Misma capa de validaciones que api_enviar_tramite (mirror completo).
    valores = {r["campo_tramite_id"]: r.get("valor_texto", "")
               for r in respuestas if "valor_texto" in r}
    veredicto = validaciones_tramite.evaluar_envio(
        tipo["campos"], tipo.get("reglas_consistencia"), valores)
    errores += veredicto["errores"]

    if errores:
        return JSONResponse(status_code=422, content={
            "errores": errores, "errores_campos": veredicto["errores_campos"]})

    # Trámite encadenado (mirror de api_enviar_tramite).
    origen_id = None
    try:
        candidato = int(form.get("origen_tramite_id") or 0)
    except ValueError:
        candidato = 0
    if candidato:
        origen = db.tramite_empleador_detalle(candidato)
        if origen and origen["sindicato_id"] == sid and origen["cuit"] == cuit:
            origen_id = candidato

    resultado = db.crear_tramite_empleador(sid, tipo_tramite_id, cuit, respuestas,
                                           advertencias=veredicto["advertencias"],
                                           origen_tramite_id=origen_id)
    if not resultado:
        raise HTTPException(400, "No se pudo crear el trámite.")
    return resultado


@app.post("/api/empresa/tramite/{tramite_id}/nota")
async def api_nota_tramite_empresa(tramite_id: int, request: Request, texto: str = Form(""),
                                    adjunto: UploadFile = File(None)):
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        raise HTTPException(403, "No autorizado")
    detalle = db.tramite_empleador_detalle(tramite_id)
    if not detalle or detalle["cuit"] != cuit:
        raise HTTPException(404, "Trámite no encontrado")
    if detalle["estado"] == "terminado":
        raise HTTPException(400, "Este trámite está terminado y no se puede modificar.")
    adjunto_datos, adjunto_mime, adjunto_nombre = None, "", ""
    if adjunto and adjunto.filename:
        adjunto_datos, adjunto_mime, adjunto_nombre = _leer_archivo_tramite(adjunto)
        if not adjunto_datos:
            raise HTTPException(400, "Adjunto inválido o supera el tamaño máximo (10 MB).")
    if not texto.strip() and not adjunto_datos:
        raise HTTPException(400, "La nota necesita texto o un adjunto.")
    db.agregar_nota_tramite_empleador(tramite_id, "empresa", texto, adjunto_datos, adjunto_mime, adjunto_nombre)
    return {"ok": True}


# ---------- Aprendizaje: subir N recibos y proponer conceptos nuevos ----------
# ---------- Convenio: carga e indexación (bloque 2 de PLAN_RAG_CONVENIO.md) ----------
# Todo gateado por el módulo "convenio", opt-in por sindicato.

MAX_PDF_CONVENIO = 30 * 1024 * 1024   # 30 MB


@app.post("/admin/convenio")
def abm_convenio(request: Request, id: str = Form(""), nombre: str = Form(...),
                  codigo: str = Form(""), activo: str = Form("si")):
    """Alta o edición de un convenio. `nombre` es lo único que va a guiar al
    trabajador en el selector, así que conviene que sea entendible."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    if not nombre.strip():
        return RedirectResponse("/admin?error=datos#convenio", status_code=303)
    if id:
        db.editar_convenio(int(id), sid, nombre, codigo, activo == "si")
    else:
        db.crear_convenio(sid, nombre, codigo)
    return RedirectResponse("/admin#convenio", status_code=303)


@app.post("/admin/convenio/documento")
async def subir_documento_convenio(
    request: Request,
    convenio_id: int = Form(...), tipo: str = Form("convenio"),
    titulo: str = Form(""), fecha_documento: str = Form(""),
    observaciones: str = Form(""), observaciones_fecha: str = Form(""),
    vigencia_desde: str = Form(""), vigencia_hasta: str = Form(""),
    confirmar_ocr: str = Form(""), archivo: UploadFile = File(...),
):
    """Guarda el PDF y dispara la indexación EN SEGUNDO PLANO.

    No indexa acá: tarda ~9 minutos (medido) y ningún request sobrevive eso.
    Devuelve enseguida con el id del documento; el panel consulta el progreso.

    Si el PDF resulta ser un escaneo y el admin no confirmó el OCR, el
    documento queda en "error" con el motivo -- OCRear cuesta plata y tiene
    que poder enterarse antes, no después."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    if not archivo or not archivo.filename:
        return RedirectResponse("/admin?error=archivo#convenio", status_code=303)
    contenido = await archivo.read()
    if len(contenido) > MAX_PDF_CONVENIO:
        return RedirectResponse("/admin?error=tamano#convenio", status_code=303)
    if not archivo.filename.lower().endswith(".pdf"):
        return RedirectResponse("/admin?error=formato#convenio", status_code=303)

    doc_id = db.crear_documento_convenio(
        convenio_id=convenio_id, sindicato_id=sid, tipo=tipo, titulo=titulo,
        fecha_documento=fecha_documento, archivo_datos=contenido,
        archivo_mime="application/pdf", archivo_nombre=archivo.filename,
        observaciones=observaciones, observaciones_fecha=observaciones_fecha,
        vigencia_desde=vigencia_desde, vigencia_hasta=vigencia_hasta)
    if not doc_id:
        return RedirectResponse("/admin?error=convenioajeno#convenio", status_code=303)

    rag.indexar_en_segundo_plano(doc_id, permitir_ocr=(confirmar_ocr == "si"))
    return RedirectResponse(f"/admin?indexando={doc_id}#convenio", status_code=303)


@app.get("/admin/convenio/documento/{documento_id}/estado")
def estado_documento_convenio(documento_id: int, request: Request):
    """Progreso de la indexación, para que el panel lo consulte cada pocos
    segundos. Payload mínimo, pensado para pedirse seguido."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    with db.get_session() as s:
        d = s.get(DocumentoConvenio, documento_id)
        if not d or d.sindicato_id != sid:
            raise HTTPException(404, "Documento no encontrado")
        return {"estado": d.estado, "fragmentos": d.fragmentos_generados,
                "error": d.error_detalle, "origen_texto": d.origen_texto,
                "paginas": d.paginas}


@app.get("/admin/convenio/documento/{documento_id}/fragmentos")
def fragmentos_documento_convenio(documento_id: int, request: Request):
    """Vista previa: devuelve TEXTO, no solo el conteo. Un troceo malo pasa
    el "se detectaron N fragmentos" sin problema y arruina todo lo de abajo;
    el admin tiene que poder leer los primeros y darse cuenta."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    with db.get_session() as s:
        d = s.get(DocumentoConvenio, documento_id)
        if not d or d.sindicato_id != sid:
            raise HTTPException(404, "Documento no encontrado")
    return {"fragmentos": db.fragmentos_de_documento(documento_id, limite=8),
            "total": d.fragmentos_generados}


@app.post("/admin/convenio/documento/{documento_id}/vigencia")
def vigencia_documento_convenio(documento_id: int, request: Request,
                                 vigente: str = Form(...)):
    """Marca un documento como vigente o no. Es lo que se usa cuando un texto
    ordenado nuevo ya incorpora actas viejas: quedan guardadas pero salen de
    la búsqueda."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    db.set_vigencia_documento(documento_id, sid, vigente == "si")
    return RedirectResponse("/admin#convenio", status_code=303)


@app.post("/admin/convenio/documento/{documento_id}/borrar")
def borrar_documento_convenio_ruta(documento_id: int, request: Request):
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    db.borrar_documento_convenio(documento_id, sid)
    return RedirectResponse("/admin#convenio", status_code=303)


@app.post("/admin/convenio/documento/{documento_id}/reindexar")
def reindexar_documento_convenio(documento_id: int, request: Request,
                                  confirmar_ocr: str = Form("")):
    """Rehace el troceo y los embeddings. Se usa al iterar la estrategia de
    troceo -- cuesta ~9 minutos pero no cuesta plata, que es justamente el
    motivo por el que se eligieron embeddings locales."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    with db.get_session() as s:
        d = s.get(DocumentoConvenio, documento_id)
        if not d or d.sindicato_id != sid:
            raise HTTPException(404, "Documento no encontrado")
    rag.indexar_en_segundo_plano(documento_id, permitir_ocr=(confirmar_ocr == "si"))
    return RedirectResponse(f"/admin?indexando={documento_id}#convenio", status_code=303)


@app.get("/admin/convenio/{convenio_id}/anteriores")
def documentos_anteriores(convenio_id: int, request: Request, fecha: str = ""):
    """Documentos vigentes anteriores a esa fecha. El panel lo consulta al
    elegir la fecha de un documento nuevo, para avisar en el momento -- que
    es cuando la persona tiene el contexto fresco."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "convenio")
    with db.get_session() as s:
        c = s.get(Convenio, convenio_id)
        if not c or c.sindicato_id != sid:
            raise HTTPException(404, "Convenio no encontrado")
    return {"anteriores": db.documentos_anteriores_a(convenio_id, fecha)}


def _conocidos_de_muestra(sid: int):
    """Lo que el tapado sabe de los recibos de muestra: de la persona nada (se
    tapa por patrones y rótulos) y del empleador sí, los CUITs del sindicato, que
    es de lo que dependen los conceptos por empleador. None con el tapado apagado."""
    return (None if preparacion.modo() == "apagado"
            else preparacion.E.Conocidos(cuits=db.cuits_conocidos(sindicato_id=sid)))


async def _leer_recibo_de_muestra(contenido: bytes, content_type: str, conocidos, sid: int):
    """Lee UN recibo de muestra para aprender sus conceptos. Lo usan la pestaña
    Aprendizaje del panel y la tarea asistida REC-04 de XSII: tapa lo que
    identifica (mejor esfuerzo), lee con el modelo de recibos, rearma lo tapado y
    deja el gasto en `UsoIA` como `aprendizaje`, también si la lectura falla
    después de haberse pagado. Devuelve `(recibo, None)` o `(None, excepcion)`.
    Un archivo que no se puede preparar (`ErrorApp`) se propaga: no hubo lectura.
    No retiene ninguna sesión de base mientras espera a la IA."""
    prep = await _preparar_para_ia(contenido, content_type, conocidos, sid, "aprendizaje")
    try:
        recibo, uso = await run_in_threadpool(extraer, contenido, content_type,
                                              db.modelo_ia("recibos"), **_para_la_ia(prep))
        if prep.tapado:
            preparacion.rearmar_recibo(recibo, prep.analisis, None,
                                       lambda cuit: db.razon_social_de_cuit(sid, cuit))
    except Exception as e:
        _registrar_uso_fallido(e, sid, "", "aprendizaje")
        return None, e
    db.registrar_uso_ia(sid, "", "aprendizaje",
                        uso["modelo"], uso["tokens_entrada"], uso["tokens_salida"],
                        uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
    return recibo, None


@app.post("/admin/aprender")
async def aprender(request: Request, archivos: list[UploadFile] = File(...)):
    """Lee varios recibos (de uno o varios empleadores) y junta los conceptos
    nuevos, deduplicados por (código, CUIT del empleador) — el mismo código
    crudo de dos empleadores distintos puede significar cosas distintas. Las
    reglas viven en `conceptos_carga` (las comparte la asistida REC-04 de XSII)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "recibos")
    conceptos_actuales = db.conceptos_como_dicts(sid)
    conocidos_sind = _conocidos_de_muestra(sid)
    recibos, fallidos = [], 0

    for archivo in archivos:
        contenido = await archivo.read()
        recibo, error = await _leer_recibo_de_muestra(contenido, archivo.content_type, conocidos_sind, sid)
        if error is not None:
            fallidos += 1
            continue
        recibos.append(recibo)

    return {
        "leidos": len(recibos), "fallidos": fallidos,
        "propuestas": conceptos_carga.proponer(conceptos_actuales, recibos),
    }


@app.post("/admin/aprender/aplicar")
def aprender_aplicar(request: Request, payload: dict):
    """Da de alta en lote los conceptos aprobados por el admin. Cada uno puede
    venir con cuit_empleador (propuesto en /admin/aprender) y codigo_generico
    (que el admin haya confirmado o cambiado en la revisión del lote). Un CUIT
    que no cumple el módulo 11 deja afuera a su concepto (lo valida
    `conceptos_carga.aplicar`, que también usa la asistida REC-04)."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "recibos")
    aprobados = payload.get("aprobados", [])
    with db.get_session() as s:
        # El mismo candado que toma la carga de REC-04 sobre este sindicato: un aplicar del panel y
        # una carga de XSII a la vez no pueden dar de alta dos veces el mismo concepto (la tabla no
        # tiene un único por (sindicato, código, empleador)).
        db.xsii_candado_de_sindicato(s, sid, "REC-04")
        r = conceptos_carga.aplicar(s, sid, aprobados)
        s.commit()
    return {"ok": True, "altas": r["altas"], "cuit_invalidos": r["cuit_invalidos"]}


# ================= Admin de plataforma =================
# Una cookie POR ROL (antes había una sola, "sesion_mitrabajo", compartida
# entre los tres) -- con una sola cookie, loguearse como trabajador en OTRA
# pestaña del mismo navegador pisaba en silencio la sesión de admin/
# plataforma que la primera pestaña necesitaba (bug real, 2026-08-16: "abro
# la app del trabajador en otra pestaña, vuelvo a la de admin a los 2
# minutos y me pide loguearme"). Con una cookie por rol, un mismo navegador
# puede tener las tres sesiones activas a la vez, cada una en su pestaña,
# sin pisarse.
COOKIE_SINDICATO = "sesion_sindicato"
COOKIE_PLATAFORMA = "sesion_plataforma"
COOKIE_TRABAJADOR = "sesion_trabajador"
COOKIE_EMPLEADOR = "sesion_empleador"
# Fiesta de Fin de Año (PLAN_FIESTA.md): el afiliado que reserva y el personal
# del sindicato que cobra la puerta. Dos cookies propias; ninguna abre /admin.
COOKIE_FIESTA = "sesion_fiesta"
COOKIE_FIESTA_OP = "sesion_fiesta_op"
# Mesa de implementación (PLAN_IMPLEMENTACION.md, I2): el usuario del SINDICATO
# en la herramienta. El equipo de Colm3na entra con su sesión de plataforma.
COOKIE_IMPLEMENTACION = "sesion_implementacion"
COOKIES_POR_ROL = {
    "sindicato": COOKIE_SINDICATO,
    "plataforma": COOKIE_PLATAFORMA,
    "trabajador": COOKIE_TRABAJADOR,
    "empleador": COOKIE_EMPLEADOR,
    "fiesta": COOKIE_FIESTA,
    "fiesta_op": COOKIE_FIESTA_OP,
    "implementacion": COOKIE_IMPLEMENTACION,
}


def sindicato_activo_empleador(request: Request) -> int:
    """Resuelve en qué sindicato está parado el empleador ahora -- mismo
    patrón que sindicato_activo_trabajador, con cuit_emp/sind_elegido_emp
    en vez de cuil_trab/sind_elegido (cookies propias, para que las dos
    sesiones convivan sin pisarse en el mismo navegador)."""
    cuit = _cuit_seguro(request)
    if not cuit:
        return 0
    sinds = db.sindicatos_de_cuit_empleador(cuit)
    if len(sinds) == 1:
        return sinds[0]["id"]
    elegido = request.cookies.get("sind_elegido_emp", "")
    if elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                return sd["id"]
    return 0


def sindicato_activo_trabajador(request: Request) -> int:
    """Resuelve en qué sindicato está parado el trabajador ahora.
    Si tiene uno solo, ese; si tiene varios, el que eligió (cookie sind_elegido).
    Devuelve 0 si no se puede determinar."""
    cuil = _cuil_seguro(request)
    if not cuil:
        return 0
    sinds = db.sindicatos_de_cuil(cuil)
    if len(sinds) == 1:
        return sinds[0]["id"]
    elegido = request.cookies.get("sind_elegido", "")
    if elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                return sd["id"]
    return 0


def sesion_actual(request: Request, rol: str) -> dict | None:
    """Sesión vigente para ESE rol puntual -- cada rol tiene su propia
    cookie (ver COOKIES_POR_ROL), así que hace falta pedir cuál se
    necesita; no hay más una sesión "genérica" del navegador."""
    payload = auth.leer_sesion(request.cookies.get(COOKIES_POR_ROL[rol], ""))
    if payload and payload.get("rol") == rol:
        return payload
    return None


def _cuil_seguro(request: Request) -> str:
    """El CUIL del trabajador logueado, tomado de la SESIÓN FIRMADA, no de la
    cookie `cuil_trab` (que es plana y falsificable, XSK H-0004). Sin sesión
    de trabajador válida devuelve "" -> las rutas tratan eso como "sin
    identidad" y no entregan datos de nadie. La cookie `cuil_trab` se sigue
    emitiendo como comodidad del cliente, pero el servidor NO le cree."""
    ses = sesion_actual(request, "trabajador")
    return (ses or {}).get("ident", "") or ""


def _cuit_seguro(request: Request) -> str:
    """El CUIT del empleador logueado, tomado de la sesión firmada (XSK H-0004)."""
    ses = sesion_actual(request, "empleador")
    return (ses or {}).get("ident", "") or ""


def slugify(nombre: str) -> str:
    import re
    s = nombre.lower().strip()
    s = re.sub(r"[áàä]", "a", s); s = re.sub(r"[éèë]", "e", s)
    s = re.sub(r"[íìï]", "i", s); s = re.sub(r"[óòö]", "o", s)
    s = re.sub(r"[úùü]", "u", s); s = re.sub(r"ñ", "n", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "sindicato"


@app.get("/plataforma", response_class=HTMLResponse)
def plataforma(request: Request):
    if not sesion_actual(request, "plataforma"):
        return templates.TemplateResponse("plataforma_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})
    if _pendiente_de_completar(request):     # primer ingreso sin terminar
        return RedirectResponse("/plataforma/completar", status_code=303)
    with db.get_session() as s:
        from sqlalchemy import func
        # El logo y el contrato no se traen (son bytes diferidos): el sello de
        # versión del logo y «¿tiene contrato?» los calcula la base.
        filas = s.exec(select(Sindicato,
                              func.coalesce(func.octet_length(Sindicato.logo_datos), 0),
                              func.coalesce(func.octet_length(Sindicato.contrato_datos), 0))
                       .order_by(Sindicato.id)).all()
        # contar usuarios por sindicato
        info = []
        for sind, logo_v, contrato_v in filas:
            n_users = len(s.exec(select(UsuarioSindicato).where(
                UsuarioSindicato.sindicato_id == sind.id)).all())
            n_trab = len(s.exec(select(Trabajador).where(
                Trabajador.sindicato_id == sind.id)).all())
            info.append({"s": sind, "usuarios": n_users, "trabajadores": n_trab,
                         "logo_v": logo_v, "tiene_contrato": bool(contrato_v)})
    uso_ia = db.uso_ia_listado()
    topes = db.topes_listado()
    topes_json = [{"id": t.id, "vigencia_desde": t.vigencia_desde,
                   "tope_maximo": t.tope_maximo, "base_minima": t.base_minima} for t in topes]
    return templates.TemplateResponse("plataforma.html", {
        "request": request, "sindicatos": info,
        "operadores": db.operadores_de_todos_los_sindicatos(),
        "tope_sindical_pct": db.obtener_tope_sindical(),
        "config_dashboard": db.config_dashboard(),
        "marca_plataforma": db.marca_plataforma(),
        "uso_ia": uso_ia,
        # Sub-pestaña "Enmascarado": los registros y el modo que rige en ESTE
        # proceso (lo dice la variable ENMASCARADO del servicio).
        "enmascarado_registros": db.registros_enmascarado(),
        "enmascarado_modo": preparacion.modo(),
        "enmascarado_ocr": lectores.ocr_disponible(),
        "enmascarado_diagnostico": preparacion.guardar_imagenes_habilitado(),
        "enmascarado_diag_entorno": entorno.ENTORNO in ("local", "pruebas"),
        "enmascarado_dias": preparacion.DIAS_IMAGENES,
        "sindicatos_uso_ia": sorted({u["sindicato"] for u in uso_ia}),
        # (id, nombre): el filtro compara contra el id que guarda la fila, pero
        # muestra el nombre lindo -- un modelo viejo que ya no está en el
        # catálogo sigue apareciendo con su id, no se esconde.
        "modelos_uso_ia": sorted({(u["modelo"], u["modelo_nombre"]) for u in uso_ia}),
        "precios_ia": precios_ia.catalogo_pantalla(),
        "modelos_ia": db.modelos_ia(),
        "usos_ia": precios_ia.USOS,
        "recibos_sospechosos": db.recibos_sospechosos_listado(),
        "catalogo_modulos": MODULOS, "modulos_iniciales": MODULOS_INICIALES,
        "convenios_grilla": convenio_fichas.convenios_disponibles(),
        "topes": topes, "topes_json": topes_json,
        "es_superadmin": _es_superadmin_plataforma(request),
        "apariencia": _apariencia_plataforma(request),
        "version": VERSION_PLATAFORMA, "fecha_version": FECHA_VERSION,
    })


@app.get("/plataforma/inicio", response_class=HTMLResponse)
def plataforma_inicio(request: Request):
    if not sesion_actual(request, "plataforma"):
        return templates.TemplateResponse("plataforma_login.html", {
            "request": request, "marca_plataforma": db.marca_plataforma()})
    if _pendiente_de_completar(request):
        return RedirectResponse("/plataforma/completar", status_code=303)
    usuario = _usuario_plataforma_de_sesion(request)
    return templates.TemplateResponse("plataforma_portada.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "es_superadmin": _es_superadmin_plataforma(request),
        # "Tu cuenta" y "Tu modelo": el genérico de transición (uid 0) no
        # tiene cuenta propia, así que no ve el selector.
        "usuario_plataforma": usuario,
        "apariencia": _apariencia_plataforma(request),
        "temas_catalogo": temas.TEMAS,
        "version": VERSION_PLATAFORMA, "fecha_version": FECHA_VERSION,
    })


@app.get("/plataforma/recibos-sospechosos/{recibo_id}/archivo")
def servir_recibo_sospechoso(recibo_id: int, request: Request):
    """Archivo original (imagen o PDF) de un recibo marcado con posible
    adulteración -- solo lo puede ver el admin de plataforma."""
    exigir_plataforma(request)
    with db.get_session() as s:
        r = s.get(ReciboSospechoso, recibo_id)
        if not r:
            raise HTTPException(404, "No encontrado")
        return BinResponse(
            content=r.archivo_datos, media_type=r.archivo_mime or "application/octet-stream",
            headers={"Cache-Control": "private, no-cache"},
        )


def _clave_transitoria_vencida(vence: str | None) -> bool:
    """True si una clave transitoria ya venció. El formato es 'AAAA-MM-DD HH:MM'
    (hora de Buenos Aires), así que comparar como texto alcanza. None = no vence."""
    return bool(vence) and fechas.ahora_texto() > vence


def _pendiente_de_completar(request: Request):
    """La fila del usuario de plataforma nominal logueado que todavía tiene que
    cambiar la clave o completar sus datos, o None. El genérico (uid 0) nunca
    está pendiente. Una sola consulta, dentro de esta función (no abre otra
    sesión anidada)."""
    ses = sesion_actual(request, "plataforma")
    if not ses or not ses.get("uid"):
        return None
    with db.get_session() as s:
        u = s.get(db.UsuarioPlataforma, ses["uid"])
        if u and u.activo and (u.debe_cambiar_clave or u.debe_completar_datos):
            return u
    return None


def _login_plataforma_nominal(usuario: str, clave: str, request: Request):
    """Núcleo del login nominal de plataforma, compartido por /plataforma/login
    y /entornos/login (SPRINT_R1.md). Devuelve:
      - (token, pendiente)  si el login es válido (pendiente=True si tiene que
        completar la cuenta),
      - "vencida"           si la clave transitoria venció,
      - None                si no corresponde (para que el llamador pruebe el
        fallback genérico o marque error).
    Registra el acceso y el login en la bitácora cuando es válido."""
    fila = db.usuario_plataforma_por_usuario(usuario)
    if not (fila and fila.activo and auth.verificar_clave(clave, fila.clave_hash)):
        return None
    if _clave_transitoria_vencida(fila.clave_vence):
        return "vencida"
    if auth.necesita_rehash(fila.clave_hash):
        _rehash_de_cuenta(db.UsuarioPlataforma, fila.id, clave)
    token = auth.crear_sesion("plataforma", id_usuario=fila.id, ident=fila.usuario)
    db.registrar_acceso("plataforma")
    db.registrar_log_plataforma("login", fila.usuario, ip=_ip_de(request))
    return (token, fila.debe_cambiar_clave or fila.debe_completar_datos)


@app.post("/plataforma/login")
def plataforma_login(request: Request, response: Response,
                     usuario: str = Form(None), cuit: str = Form(None), clave: str = Form(...)):
    # `usuario` es el campo nuevo (login nominal); `cuit` se acepta por
    # compatibilidad con el login genérico de transición.
    usuario = (usuario or cuit or "").strip()
    if _login_bloqueado(request):
        return RedirectResponse("/plataforma?error=espera", status_code=303)
    res = _login_plataforma_nominal(usuario, clave, request)
    if res == "vencida":
        _login_fallo(request)
        return RedirectResponse("/plataforma?error=vencida", status_code=303)
    if res:
        _login_ok(request)
        token, pendiente = res
        resp = RedirectResponse("/plataforma/completar" if pendiente else "/plataforma/inicio",
                                status_code=303)
        set_cookie_segura(resp, COOKIE_PLATAFORMA, token)
        return resp
    # Genérico por variable de entorno (login de transición). Apagado por
    # defecto al cerrar R1 (etapa 4); reversible con LOGIN_GENERICO=1.
    if entorno.LOGIN_GENERICO_HABILITADO and auth.verificar_plataforma(clave, usuario):
        _login_ok(request)
        token = auth.crear_sesion("plataforma")     # uid 0 = genérico
        db.registrar_acceso("plataforma")
        db.registrar_log_plataforma("login", "generico", ip=_ip_de(request))
        resp = RedirectResponse("/plataforma/inicio", status_code=303)
        set_cookie_segura(resp, COOKIE_PLATAFORMA, token)
        return resp
    _login_fallo(request)
    return RedirectResponse("/plataforma?error=1", status_code=303)


# ---- Primer ingreso: cambio de clave + carga de datos obligatorios ----

def _clave_debil(nueva: str, clave_hash_actual: str) -> str | None:
    """Motivo por el que una clave nueva no sirve, o None si está bien.
    Mínimo 10 caracteres y distinta de la transitoria (SPRINT_R1.md)."""
    if len((nueva or "")) < 10:
        return "La clave nueva tiene que tener al menos 10 caracteres."
    if auth.verificar_clave(nueva, clave_hash_actual):
        return "La clave nueva tiene que ser distinta de la transitoria."
    return None


_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _sin_clave_vigente():
    """Una cuenta de plataforma sin clave vigente (`clave_hash` vacío) no puede
    elegir una desde una sesión que ya tenía abierta: la primera clave la pone
    un superadmin o la consola del servidor. Se cierra la sesión y vuelve al
    ingreso. Falla cerrado: completar la cuenta exige haber entrado con una
    clave que siga valiendo."""
    resp = RedirectResponse("/plataforma", status_code=303)
    resp.delete_cookie(COOKIE_PLATAFORMA)
    return resp


@app.get("/plataforma/completar", response_class=HTMLResponse)
def plataforma_completar(request: Request):
    fila = _pendiente_de_completar(request)
    if not fila:
        # Sin sesión nominal pendiente: al panel (o al login si no hay sesión).
        return RedirectResponse("/plataforma/inicio", status_code=303)
    if not fila.clave_hash:
        return _sin_clave_vigente()
    return templates.TemplateResponse("plataforma_completar.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(), "u": fila})


@app.post("/plataforma/completar")
def plataforma_completar_guardar(
        request: Request, clave_nueva: str = Form(...), clave_repetir: str = Form(...),
        cuil: str = Form(""), dni: str = Form(""), email: str = Form(""),
        direccion: str = Form(""), telefono: str = Form("")):
    fila = _pendiente_de_completar(request)
    if not fila:
        return RedirectResponse("/plataforma/inicio", status_code=303)
    if not fila.clave_hash:
        return _sin_clave_vigente()

    def _volver(msg, codigo=""):
        return templates.TemplateResponse("plataforma_completar.html", {
            "request": request, "marca_plataforma": db.marca_plataforma(),
            "u": fila, "error": msg, "codigo_error": codigo,
            "datos": {"cuil": cuil, "dni": dni, "email": email,
                      "direccion": direccion, "telefono": telefono}}, status_code=400)

    if clave_nueva != clave_repetir:
        return _volver("Las dos claves no coinciden.")
    motivo = _clave_debil(clave_nueva, fila.clave_hash)
    if motivo:
        return _volver(motivo)
    cuil_n = re.sub(r"[^0-9]", "", cuil or "")
    if len(cuil_n) != 11:
        return _volver("El CUIL tiene que tener 11 dígitos.")
    # El CUIL del usuario de plataforma nace acá: con su verificador.
    if _cuil_mal(cuil_n):
        return _volver("El CUIL no es válido: revisá los 11 números.", "E-IDENT-01")
    if not (dni or "").strip():
        return _volver("El DNI es obligatorio.")
    if not _RE_EMAIL.match((email or "").strip()):
        return _volver("El mail no tiene un formato válido.")
    if db.email_plataforma_en_uso(email, excepto_id=fila.id):
        return _volver("Ese mail ya está en uso por otro usuario de plataforma.")
    if not (direccion or "").strip():
        return _volver("La dirección es obligatoria.")
    if not (telefono or "").strip():
        return _volver("El teléfono es obligatorio.")

    db.completar_usuario_plataforma(
        fila.id, auth.hashear_clave(clave_nueva), cuil_n, dni, email, direccion, telefono)
    db.registrar_log_plataforma("completar_cuenta", fila.usuario, ip=_ip_de(request))
    return RedirectResponse("/plataforma/inicio", status_code=303)


# ---- Gestión de usuarios de plataforma (solo superadmin, SPRINT_R1.md etapa 3) ----

def _usuario_plataforma_de_sesion(request: Request):
    """La fila del usuario de plataforma logueado, o None si es el genérico
    (uid 0) o no hay sesión."""
    ses = sesion_actual(request, "plataforma")
    if not ses or not ses.get("uid"):
        return None
    return db.usuario_plataforma_por_id(ses["uid"])


def _es_superadmin_plataforma(request: Request) -> bool:
    """True para un usuario nominal con rol superadmin, o para el genérico de
    transición (uid 0), que hace de superadmin hasta que se lo saque."""
    ses = sesion_actual(request, "plataforma")
    if not ses:
        return False
    if not ses.get("uid"):
        return True                       # genérico de transición
    u = db.usuario_plataforma_por_id(ses["uid"])
    return bool(u and u.activo and u.rol == "superadmin")


def _exigir_superadmin_plataforma(request: Request):
    exigir_plataforma(request)
    if not _es_superadmin_plataforma(request):
        raise HTTPException(403, "Solo un superadmin de plataforma puede gestionar usuarios.")


def _quien_plataforma(request: Request) -> str:
    """El nombre de usuario que hace la acción, para la bitácora."""
    u = _usuario_plataforma_de_sesion(request)
    return u.usuario if u else "generico"


def _apariencia_plataforma(request: Request) -> dict:
    """El modelo de diseño con que se pinta el panel de plataforma para quien
    mira (PLAN_TEMAS.md): el suyo o el por defecto, y siempre la paleta de
    Colm3na."""
    ses = sesion_actual(request, "plataforma") or {}
    return db.apariencia_plataforma(ses.get("uid"))


@app.post("/plataforma/apariencia/mia")
def plataforma_apariencia_mia(request: Request, tema: str = Form("")):
    """El usuario de plataforma elige su modelo de diseño: vive en su fila de
    UsuarioPlataforma. "" vuelve al por defecto. El genérico de transición no
    tiene fila donde guardarlo."""
    exigir_plataforma(request)
    ses = sesion_actual(request, "plataforma") or {}
    if not ses.get("uid"):
        raise HTTPException(400, "El usuario genérico no guarda un modelo propio.")
    if not db.guardar_tema_plataforma(ses["uid"], tema):
        raise HTTPException(400, "Ese modelo no existe.")
    return {"ok": True, "tema": temas.tema_valido(tema) or ""}


@app.get("/plataforma/usuarios", response_class=HTMLResponse)
def plataforma_usuarios(request: Request):
    if not sesion_actual(request, "plataforma"):
        return RedirectResponse("/plataforma", status_code=303)
    if _pendiente_de_completar(request):
        return RedirectResponse("/plataforma/completar", status_code=303)
    if not _es_superadmin_plataforma(request):
        raise HTTPException(403, "Solo un superadmin puede ver esta sección.")
    return templates.TemplateResponse("plataforma_usuarios.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "es_superadmin": True,
        "apariencia": _apariencia_plataforma(request),
        "version": VERSION_PLATAFORMA, "fecha_version": FECHA_VERSION,
        "usuarios": db.listar_usuarios_plataforma(),
        "aviso": request.query_params.get("aviso", ""),
    })


@app.get("/plataforma/prueba-lectura")
def plataforma_prueba_lectura(request: Request, base: str = Query(""), primario: str = Query(""),
                              acento: str = Query(""), apoyo: str = Query("")):
    """La prueba de lectura de los colores de un sindicato (PLAN_TEMAS.md, D4),
    para la ficha del sindicato en plataforma: la misma que ve el Super Admin
    en la pestaña Apariencia."""
    exigir_plataforma(request)
    return {"avisos": temas.prueba_de_lectura(base, primario, acento, apoyo)}


async def _normalizar_foto_subida(archivo: UploadFile) -> dict:
    """Lee y normaliza (gris + color, `fotos_tema.normalizar`) la foto que
    llegó en un formulario. Una foto que no sirve es un 400 con el motivo,
    nunca un 500. Lo usan las dos puertas de fotos de portada: la biblioteca
    de plataforma y las fotos propias del sindicato en Apariencia."""
    try:
        return fotos_tema.normalizar(await archivo.read())
    except fotos_tema.FotoInvalida as e:
        raise HTTPException(400, str(e))


@app.get("/plataforma/fotos-tema")
def plataforma_fotos_tema(request: Request, tema: str = Query(temas.TEMA_DEFECTO)):
    """La biblioteca GLOBAL de fotos de un modelo, sin los bytes (las propias
    de cada sindicato no entran: son de ellos)."""
    exigir_plataforma(request)
    if temas.tema_valido(tema) is None:
        raise HTTPException(400, "Ese modelo no existe.")
    return {"tema": tema, "fotos": db.fotos_de_tema(tema)}


@app.post("/plataforma/fotos-tema")
async def plataforma_fotos_tema_subir(request: Request, tema: str = Form(...),
                                      archivo: UploadFile = File(...), descripcion: str = Form(""),
                                      foco_x: float = Form(0.5), foco_y: float = Form(0.5)):
    """Sube una foto a la biblioteca de un modelo: se normaliza acá (gris,
    niveles y brillo parejos) y queda como borrador hasta publicarla."""
    exigir_plataforma(request)
    if temas.tema_valido(tema) is None:
        raise HTTPException(400, "Ese modelo no existe.")
    normalizada = await _normalizar_foto_subida(archivo)
    fid = db.crear_foto_tema(temas.tema_valido(tema), normalizada, descripcion,
                             _quien_plataforma(request), foco_x, foco_y)
    db.registrar_log_plataforma("foto_tema_alta", _quien_plataforma(request), objetivo=str(fid),
                                ip=_ip_de(request), detalle=f"tema={tema}")
    return {"ok": True, "id": fid, "ancho": normalizada["ancho"], "alto": normalizada["alto"]}


@app.post("/plataforma/fotos-tema/{foto_id}")
def plataforma_fotos_tema_editar(request: Request, foto_id: int, descripcion: str = Form(None),
                                 foco_x: float = Form(None), foco_y: float = Form(None),
                                 publicada: str = Form(None), todos_los_sindicatos: str = Form(None),
                                 sindicatos: list[str] = Form(None)):
    """Descripción, punto de interés, publicación y para qué sindicatos."""
    exigir_plataforma(request)
    campos = {k: v for k, v in {"descripcion": descripcion, "foco_x": foco_x, "foco_y": foco_y,
                                "sindicatos": sindicatos}.items() if v is not None}
    for k, v in (("publicada", publicada), ("todos_los_sindicatos", todos_los_sindicatos)):
        if v is not None:
            campos[k] = v in ("1", "true", "on", "si", "sí")
    if not db.editar_foto_tema(foto_id, **campos):
        raise HTTPException(404, "Sin foto")
    db.registrar_log_plataforma("foto_tema_edicion", _quien_plataforma(request), objetivo=str(foto_id),
                                ip=_ip_de(request), detalle=",".join(sorted(campos)))
    return {"ok": True}


@app.post("/plataforma/fotos-tema/{foto_id}/archivo")
async def plataforma_fotos_tema_reemplazar(request: Request, foto_id: int,
                                           archivo: UploadFile = File(...)):
    """Vuelve a subir el archivo de una foto que ya existe: las de antes del
    2026-10-29 no tienen versión en color. Se normaliza igual que una nueva;
    el id, el foco, la publicación y la disponibilidad quedan como estaban."""
    exigir_plataforma(request)
    normalizada = await _normalizar_foto_subida(archivo)
    if not db.reemplazar_archivo_foto_tema(foto_id, normalizada):
        raise HTTPException(404, "Sin foto")
    db.registrar_log_plataforma("foto_tema_archivo", _quien_plataforma(request), objetivo=str(foto_id),
                                ip=_ip_de(request))
    return {"ok": True, "id": foto_id, "ancho": normalizada["ancho"], "alto": normalizada["alto"]}


@app.post("/plataforma/fotos-tema/{foto_id}/borrar")
def plataforma_fotos_tema_borrar(request: Request, foto_id: int):
    exigir_plataforma(request)
    if not db.borrar_foto_tema(foto_id):
        raise HTTPException(404, "Sin foto")
    db.registrar_log_plataforma("foto_tema_baja", _quien_plataforma(request), objetivo=str(foto_id),
                                ip=_ip_de(request))
    return {"ok": True}


@app.post("/plataforma/usuarios")
def plataforma_usuarios_crear(request: Request, usuario: str = Form(...), nombre: str = Form(""),
                              rol: str = Form("admin"), clave_transitoria: str = Form(...)):
    _exigir_superadmin_plataforma(request)
    if len(clave_transitoria) < 8:
        return RedirectResponse("/plataforma/usuarios?aviso=clave_corta", status_code=303)
    fila, motivo = db.crear_usuario_plataforma(
        usuario, nombre, rol, auth.hashear_clave(clave_transitoria), _quien_plataforma(request))
    if motivo:
        return RedirectResponse("/plataforma/usuarios?aviso=existe", status_code=303)
    db.registrar_log_plataforma("alta", _quien_plataforma(request), objetivo=fila.usuario,
                                ip=_ip_de(request), detalle=f"rol={fila.rol}")
    return RedirectResponse("/plataforma/usuarios?aviso=creado", status_code=303)


@app.post("/plataforma/usuarios/{uid}/editar")
def plataforma_usuarios_editar(uid: int, request: Request, nombre: str = Form(""),
                               rol: str = Form("admin")):
    _exigir_superadmin_plataforma(request)
    objetivo = db.usuario_plataforma_por_id(uid)
    if not objetivo:
        raise HTTPException(404, "No existe ese usuario.")
    # No dejar que se le saque el superadmin al último superadmin activo.
    if objetivo.rol == "superadmin" and rol != "superadmin" and db.superadmins_activos() <= 1:
        return RedirectResponse("/plataforma/usuarios?aviso=ultimo", status_code=303)
    db.editar_usuario_plataforma(uid, nombre, rol)
    db.registrar_log_plataforma("edicion", _quien_plataforma(request), objetivo=objetivo.usuario,
                                ip=_ip_de(request), detalle=f"rol={rol}")
    return RedirectResponse("/plataforma/usuarios?aviso=editado", status_code=303)


@app.post("/plataforma/usuarios/{uid}/activar")
def plataforma_usuarios_activar(uid: int, request: Request, activo: str = Form("")):
    _exigir_superadmin_plataforma(request)
    objetivo = db.usuario_plataforma_por_id(uid)
    if not objetivo:
        raise HTTPException(404, "No existe ese usuario.")
    activar = activo == "1"
    # Guarda del último superadmin activo (SPRINT_R1.md).
    if not activar and objetivo.rol == "superadmin" and db.superadmins_activos() <= 1:
        return RedirectResponse("/plataforma/usuarios?aviso=ultimo", status_code=303)
    db.set_activo_usuario_plataforma(uid, activar)
    db.registrar_log_plataforma("activacion" if activar else "desactivacion",
                                _quien_plataforma(request), objetivo=objetivo.usuario,
                                ip=_ip_de(request))
    return RedirectResponse("/plataforma/usuarios?aviso=" + ("activado" if activar else "desactivado"),
                            status_code=303)


@app.post("/plataforma/usuarios/{uid}/resetear")
def plataforma_usuarios_resetear(uid: int, request: Request, clave_transitoria: str = Form(...)):
    _exigir_superadmin_plataforma(request)
    objetivo = db.usuario_plataforma_por_id(uid)
    if not objetivo:
        raise HTTPException(404, "No existe ese usuario.")
    if len(clave_transitoria) < 8:
        return RedirectResponse("/plataforma/usuarios?aviso=clave_corta", status_code=303)
    db.resetear_clave_plataforma(uid, auth.hashear_clave(clave_transitoria))
    db.registrar_log_plataforma("reseteo", _quien_plataforma(request), objetivo=objetivo.usuario,
                                ip=_ip_de(request))
    return RedirectResponse("/plataforma/usuarios?aviso=reseteado", status_code=303)


@app.post("/plataforma/config")
def plataforma_config(request: Request, tope_sindical_pct: str = Form(...)):
    """El tope sindical se escribe con coma, como en Argentina ("2,5"); se
    acepta también con punto. Algo que no es un número no se guarda."""
    exigir_plataforma(request)
    try:
        valor = float((tope_sindical_pct or "").strip().replace(",", "."))
    except ValueError:
        return RedirectResponse("/plataforma?error=tope#config", status_code=303)
    db.set_tope_sindical(valor)
    return RedirectResponse("/plataforma?config=ok", status_code=303)


@app.post("/plataforma/config-dashboard")
def plataforma_config_dashboard(
    request: Request,
    semaforo_verde_hasta_dias: int = Form(...),
    semaforo_amarillo_hasta_dias: int = Form(...),
    dashboard_consultas_bot_habilitado: bool = Form(False),
):
    """Parámetros del Panel Sindical (docs/DASHBOARD.md §2.3), mismos para
    todos los sindicatos. set_config_dashboard ignora umbrales incoherentes
    (verde tiene que ser menor que amarillo)."""
    exigir_plataforma(request)
    db.set_config_dashboard(semaforo_verde_hasta_dias, semaforo_amarillo_hasta_dias,
                             dashboard_consultas_bot_habilitado)
    return RedirectResponse("/plataforma?config=ok#config", status_code=303)


@app.post("/plataforma/modelos-ia")
def plataforma_modelos_ia(request: Request,
                          modelo_recibos: str = Form(""),
                          modelo_convenio: str = Form(""),
                          modelo_asistente: str = Form(""),
                          modelo_asistente_tramites: str = Form(""),
                          modelo_grilla_salarial: str = Form(""),
                          modelo_xsii: str = Form("")):
    """Qué modelo de Anthropic usa cada parte de la app. Solo plataforma: la
    API la paga la plataforma, no el sindicato, y un cambio acá vale para
    todos los sindicatos a la vez.

    db.set_modelos_ia deja como estaba cualquier id que no esté en el
    catálogo -- el <select> solo ofrece los del catálogo, así que llegar acá
    con otra cosa significa un POST armado a mano."""
    exigir_plataforma(request)
    db.set_modelos_ia({"recibos": modelo_recibos, "convenio": modelo_convenio,
                       "asistente": modelo_asistente,
                       "asistente_tramites": modelo_asistente_tramites,
                       "grilla_salarial": modelo_grilla_salarial,
                       "xsii": modelo_xsii})
    return RedirectResponse("/plataforma?config=ok#usoia-modelos", status_code=303)


# ---------- Diagnóstico del enmascarado (TRANSITORIO, solo Pruebas) ----------
# Las imágenes original y enviada de cada documento, para ver qué se tapó de
# verdad. 404 fuera de local/pruebas aunque hubiera filas: la original tiene
# datos personales y no se muestra en la demo ni en producción.

def _exigir_diagnostico(request: Request):
    exigir_plataforma(request)
    if entorno.ENTORNO not in ("local", "pruebas"):
        raise HTTPException(404)


@app.get("/plataforma/enmascarado/{registro_id}/imagen/{cual}")
def enmascarado_imagen(request: Request, registro_id: int, cual: str):
    _exigir_diagnostico(request)
    datos = db.imagen_enmascarado(registro_id, cual)
    if not datos:
        raise HTTPException(404)
    return Response(content=datos, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.get("/plataforma/enmascarado/{registro_id}", response_class=HTMLResponse)
def enmascarado_comparar(request: Request, registro_id: int):
    """Las dos imágenes lado a lado: la que subió la persona y la que recibió
    la IA. Página mínima a propósito: es una herramienta de diagnóstico."""
    _exigir_diagnostico(request)
    if not db.imagen_enmascarado(registro_id, "original"):
        raise HTTPException(404)
    base = f"/plataforma/enmascarado/{registro_id}/imagen"
    return HTMLResponse(f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Colm3na — Diagnóstico del enmascarado #{registro_id}</title>
<style>body{{margin:0;font-family:system-ui,sans-serif;background:#f6f7f9;color:#152238}}
header{{background:#152238;color:#fff;padding:12px 18px;font-size:14px}}
main{{display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:16px}}
@media (max-width:900px){{main{{grid-template-columns:1fr}}}}
figure{{margin:0;background:#fff;border:1px solid #e4e7ec;border-radius:12px;padding:10px}}
figcaption{{font-size:12px;color:#5b6478;text-transform:uppercase;letter-spacing:.6px;margin-bottom:8px}}
img{{width:100%;height:auto;display:block}}</style></head><body>
<header>Diagnóstico del enmascarado · registro #{registro_id} · solo Pruebas, se borra a los {preparacion.DIAS_IMAGENES} días</header>
<main><figure><figcaption>Lo que subió la persona</figcaption><img src="{base}/original" alt="Original"></figure>
<figure><figcaption>Lo que recibió la IA</figcaption><img src="{base}/enviada" alt="Enviada a la IA"></figure></main>
</body></html>""", headers={"Cache-Control": "no-store"})


@app.post("/plataforma/enmascarado/imagenes/borrar")
def enmascarado_borrar_imagenes(request: Request):
    _exigir_diagnostico(request)
    n = db.borrar_imagenes_enmascarado()
    return RedirectResponse(f"/plataforma?imagenes_borradas={n}#usoia-enmascarado", status_code=303)


@app.post("/plataforma/probar-modelos")
async def plataforma_probar_modelos(request: Request,
                                    archivo: UploadFile = File(...),
                                    tipo: str = Form("recibo"),
                                    modelos: list[str] = Form([]),
                                    tapado: str = Form("")):
    """Banco de pruebas: lee el MISMO archivo con dos o más modelos y
    devuelve, lado a lado, qué leyó cada uno, cuánto tardó y cuánto costó.

    Es lo único que contesta la pregunta que el listado de consumo no puede:
    el listado dice cuánto sale cada modelo, no si el barato lee bien. Sin
    esto, bajar de modelo sería a ciegas.

    Tres decisiones:
    - Las llamadas van EN PARALELO. Van a la misma API y no se estorban; en
      serie, cuatro modelos serían casi un minuto de espera colgado del
      navegador. Pero el archivo se prepara UNA vez y las N llamadas comparten
      la misma imagen: convertir un PDF por cada modelo, en paralelo, es CPU y
      memoria multiplicadas por N sobre un worker que en Pruebas tiene medio
      núcleo y 512 MB -- y ahí el worker se cae y Render devuelve un 502.
    - Cada lectura se registra en UsoIA con tipo "prueba", sin sindicato: es
      gasto real y el total de la pantalla tiene que seguir siendo el gasto
      real. Filtrable aparte, para que no ensucie el consumo de producción.
    - Un modelo que falla NO tumba la comparación: vuelve con su error al
      lado de los que sí contestaron, que es justo lo que hay que ver.
    """
    import json
    exigir_plataforma(request)
    if tipo not in ("recibo", "aportes"):
        raise HTTPException(422, "Tipo de archivo desconocido.")
    elegidos = [m for m in dict.fromkeys(modelos) if precios_ia.modelo_valido(m)]
    if not elegidos:
        raise HTTPException(422, "Elegí al menos un modelo del catálogo.")
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(422, "El archivo llegó vacío.")
    leer = extraer_aportes if tipo == "aportes" else extraer
    try:
        imagen = await run_in_threadpool(preparar_imagen, contenido, archivo.content_type)
    except imagenes.FormatoNoAdmitido:
        raise ErrorApp("E-IMAGEN-02")
    except Exception as e:
        # Un PDF ilegible falla acá, antes de gastar un solo crédito.
        print(f"[banco de pruebas] no se pudo preparar el archivo: {type(e).__name__}: {e}")
        raise HTTPException(422, "No se pudo abrir el archivo. ¿Es una imagen o un PDF?")

    # "Comparar también con el documento tapado" (PLAN_ENMASCARADO.md, bloque
    # 4): cada modelo lee además la versión tapada, en la columna de al lado.
    # Es la prueba de que tapar no le cambia la lectura: mismo modelo, mismo
    # archivo, y la tabla línea por línea marca cualquier diferencia. Sin nada
    # conocido de antemano (como el aprendizaje del admin): el banco no es de
    # un afiliado.
    prep = None
    if tapado:
        prep = await run_in_threadpool(preparacion.preparar, contenido, archivo.content_type,
                                       None, "activo")
        rid = db.registrar_enmascarado(None, "prueba", prep.registro)
        await _guardar_diagnostico(rid, prep, contenido, archivo.content_type)
    tareas = [(m, False) for m in elegidos]
    if prep is not None and prep.tapado:
        tareas = [t for m in elegidos for t in ((m, False), (m, True))]
    lecturas = await asyncio.gather(
        *(run_in_threadpool(leer, contenido, archivo.content_type, m,
                            prep.imagen if t else imagen,
                            **({"aviso_enmascarado": True} if t else {}))
          for m, t in tareas),
        return_exceptions=True)

    salida, referencia, leidas = [], None, []
    for (modelo, es_tapado), r in zip(tareas, lecturas):
        nombre = precios_ia.nombre(modelo) + (" — tapado" if es_tapado else "")
        fila = {"modelo": modelo, "nombre": nombre, "tapado": es_tapado,
                "precio_txt": precios_ia.precio_txt(precios_ia.modelo(modelo))}
        if isinstance(r, BaseException):
            # El error crudo a la vista: acá lo lee quien administra la
            # plataforma, y "modelo inexistente" y "sin cuota" se arreglan de
            # maneras muy distintas.
            print(f"[banco de pruebas] {modelo}: {type(r).__name__}: {r}")
            # Si la API llegó a contestar, esa llamada se pagó: se registra
            # igual. Un modelo que falla es justo donde interesa saber cuánto
            # costó el intento.
            _registrar_uso_fallido(r, None, "", "prueba")
            # ErrorLectura ya explica el problema en castellano; cualquier
            # otra cosa viene de la API o de la red y ahí el TIPO es la mitad
            # del diagnóstico (NotFoundError y RateLimitError se arreglan de
            # maneras muy distintas).
            detalle = str(r) if isinstance(r, ErrorLectura) else f"{type(r).__name__}: {r}"
            fila.update({"ok": False, "error": detalle[:240]})
            salida.append(fila)
            continue
        datos, uso = r
        db.registrar_uso_ia(None, "", "prueba", uso["modelo"], uso["tokens_entrada"],
                            uso["tokens_salida"], uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
        if es_tapado:
            # Lo que se le tapó vuelve con lo leído acá, como en las rutas de
            # verdad: la comparación es contra el recibo tal como lo usa la app.
            if tipo == "aportes":
                preparacion.rearmar_aportes(datos, prep.analisis, None)
            else:
                preparacion.rearmar_recibo(datos, prep.analisis, None)
        p = precios_ia.precios(uso["modelo"])
        costo = precios_ia.costo(uso["tokens_entrada"], uso["tokens_salida"], p[0], p[1]) if p else None
        resumen = resumen_comparable(tipo, datos)
        if referencia is None:
            referencia = resumen
        fila.update({
            "ok": True,
            "tokens_entrada": uso["tokens_entrada"], "tokens_salida": uso["tokens_salida"],
            "duracion_txt": precios_ia.segundos(uso.get("duracion_ms", 0)),
            "costo_txt": precios_ia.usd(costo),
            # `comparar` y no `valor`: un CUIT con guiones y otro sin guiones
            # son el mismo CUIT (la app los normaliza en los cuatro lugares
            # donde los usa), y marcarlo en rojo sería gritar por algo que no
            # cambia nada. El rojo se guarda para lo que de verdad difiere.
            "resumen": [{"etiqueta": d["etiqueta"], "valor": d["valor"],
                         "igual": any(d["etiqueta"] == r["etiqueta"] and d["comparar"] == r["comparar"]
                                      for r in referencia)}
                        for d in resumen],
            "json": json.dumps(datos, ensure_ascii=False, indent=1),
        })
        salida.append(fila)
        leidas.append((nombre, datos))

    # La comparación línea por línea es la que contesta la pregunta que el
    # resumen deja abierta: dos modelos pueden coincidir en los totales y aun
    # así clasificar distinto una línea, y ESE campo (`tipo`) alimenta la
    # retención sindical y el tope del 2%. Solo aplica a un recibo (un
    # comprobante de ARCA no tiene líneas) y con dos lecturas o más.
    enmascarado = None
    if prep is not None:
        r = prep.registro
        enmascarado = {
            "tapado": prep.tapado, "camino": r.get("camino"), "motivo": r.get("motivo"),
            "cajas": r.get("cajas"), "fugas": r.get("fugas"), "total_ms": r.get("total_ms"),
            # La imagen TAL COMO la recibe la IA: es la que hay que mirar.
            "imagen": (f"data:{prep.imagen[1]};base64,{prep.imagen[0]}"
                       if prep.tapado and prep.imagen else None),
        }
    return {"tipo": tipo, "archivo": archivo.filename or "", "modelos": salida,
            "lineas": comparar_lineas(leidas) if tipo == "recibo" and len(leidas) > 1 else None,
            "modelos_leidos": [n for n, _ in leidas], "enmascarado": enmascarado}


ESTADOS_TOPE = ("verificado", "derivado", "por_verificar", "SOSPECHOSO")


def _parse_numero_tope(texto: str) -> float:
    """Los montos de esta pantalla se escriben SIN separador de miles y con
    coma para los decimales (ej. 4594798,23) -- convención argentina, para
    que no choque con el separador de miles que usa Python al mostrarlos.
    Un punto en el texto es un error de formato, no un separador válido acá
    (evita el caso ambiguo de no saber si es de miles o decimal)."""
    texto = (texto or "").strip()
    if "." in texto:
        raise ValueError("punto no permitido")
    return float(texto.replace(",", "."))


@app.post("/plataforma/tope")
def plataforma_tope(
    request: Request,
    id: str = Form(""), vigencia_desde: str = Form(...),
    tope_maximo: str = Form(...), base_minima: str = Form(...),
    estado: str = Form("por_verificar"), fuente: str = Form(""),
    confirmado: str = Form(""),
):
    """Alta/edición de un tope de base imponible (un solo endpoint, mismo
    patrón que /admin/formula). El JS del panel ya avisa con un confirm()
    si el valor es menor al del período anterior -- acá se vuelve a
    chequear igual del lado del servidor (esconder/advertir en el cliente
    no alcanza, mismo criterio que el resto de la app)."""
    exigir_plataforma(request)
    if estado not in ESTADOS_TOPE:
        estado = "por_verificar"
    try:
        tope_maximo_val = _parse_numero_tope(tope_maximo)
        base_minima_val = _parse_numero_tope(base_minima)
    except ValueError:
        return RedirectResponse("/plataforma?error=topeformato#topes", status_code=303)
    tope_id = int(id) if id else None
    anterior = db.tope_anterior_a(vigencia_desde, excluir_id=tope_id)
    if anterior and confirmado != "1" and (
        tope_maximo_val < anterior["tope_maximo"] or base_minima_val < anterior["base_minima"]
    ):
        return RedirectResponse("/plataforma?error=topebajo#topes", status_code=303)
    if tope_id:
        if not db.editar_tope(tope_id, tope_maximo_val, base_minima_val, estado, fuente):
            return RedirectResponse("/plataforma?error=topenoexiste#topes", status_code=303)
    else:
        if not db.crear_tope(vigencia_desde, tope_maximo_val, base_minima_val, estado, fuente):
            return RedirectResponse("/plataforma?error=topeduplicado#topes", status_code=303)
    return RedirectResponse("/plataforma#topes", status_code=303)


@app.post("/plataforma/tope/borrar")
def plataforma_tope_borrar(request: Request, id: int = Form(...)):
    exigir_plataforma(request)
    db.borrar_tope(id)
    return RedirectResponse("/plataforma#topes", status_code=303)


@app.post("/plataforma/marca")
async def plataforma_marca(
    request: Request,
    color_primario: str = Form("#152238"), color_secundario: str = Form("#1a7a6b"),
    color_acento: str = Form("#b23a2e"), logo: UploadFile = File(None),
    logo_oscuro: UploadFile = File(None),
):
    """Marca de 'Mi Trabajo' (logins y panel de plataforma) — mismo patrón que
    la marca de un sindicato, pero para la plataforma misma. Dos logos: uno
    para fondo claro (logins) y uno para fondo oscuro (encabezados).

    Ya no recibe «Portada clara» (auditoría R2-03, 2026-10-25): con los dos
    modelos de diseño la portada la define el modelo que elige cada persona,
    y la casilla no cambiaba nada. La columna sigue en la base, sin uso."""
    exigir_plataforma(request)
    logo_datos, logo_mime, logo_flag = (None, "", "")
    if logo and logo.filename:
        logo_datos, logo_mime, logo_flag = _leer_logo(logo)
    logo_datos_osc, logo_mime_osc, logo_flag_osc = (None, "", "")
    if logo_oscuro and logo_oscuro.filename:
        logo_datos_osc, logo_mime_osc, logo_flag_osc = _leer_logo(logo_oscuro)
    # Se sube UNA versión a color y el sistema arma la otra (silueta blanca para
    # fondo oscuro, silueta del color más oscuro de la marca para fondo claro).
    # Solo reemplaza lo que él mismo generó antes ("auto…") o lo que está vacío:
    # una versión subida a mano nunca se pisa.
    actual = db.marca_plataforma() or {}
    oscuro_de_marca = logos.color_mas_oscuro([color_primario, color_secundario, color_acento])

    def _reemplazable(flag: str) -> bool:
        return not flag or flag.startswith("auto")

    if logo_datos and not logo_datos_osc and _reemplazable(actual.get("logo_oscuro") or ""):
        base = logos.recortar(logo_datos, logo_mime)
        gen = logos.monocromo(*base, "#ffffff")
        if gen[0] is not base[0]:
            logo_datos_osc, logo_mime_osc, logo_flag_osc = gen[0], gen[1], "auto.png"
    elif logo_datos_osc and not logo_datos and _reemplazable(actual.get("logo") or ""):
        base = logos.recortar(logo_datos_osc, logo_mime_osc)
        gen = logos.monocromo(*base, oscuro_de_marca)
        if gen[0] is not base[0]:
            logo_datos, logo_mime, logo_flag = gen[0], gen[1], "auto.png"
    db.set_marca_plataforma(color_primario, color_secundario, color_acento,
                             logo_datos, logo_mime, logo_flag,
                             logo_datos_oscuro=logo_datos_osc, logo_mime_oscuro=logo_mime_osc,
                             logo_oscuro_flag=logo_flag_osc)
    return RedirectResponse("/plataforma?marca=ok", status_code=303)


@app.get("/plataforma/salir")
def plataforma_salir():
    resp = RedirectResponse("/plataforma", status_code=303)
    resp.delete_cookie(COOKIE_PLATAFORMA)
    return resp


@app.post("/plataforma/sindicato")
async def plataforma_alta_sindicato(
    request: Request,
    nombre: str = Form(...), descripcion: str = Form(""),
    cuit: str = Form(""), direccion: str = Form(""), mail: str = Form(""),
    telefonos: str = Form(""), autoridad: str = Form(""), cargo_autoridad: str = Form(""),
    color_primario: str = Form("#152238"),
    color_secundario: str = Form("#1a7a6b"),
    color_acento: str = Form("#b23a2e"),
    color_base: str = Form("#0f1b2d"),
    color_destacado: str = Form("#E5188F"),
    logo: UploadFile = File(None), firma: UploadFile = File(None),
    modulos_habilitados: list[str] = Form(default=[]),
    clausula_confidencialidad: bool = Form(False),
    acepta_mail_declarado: bool = Form(False),
    contrato: UploadFile = File(None),
    convenio_grilla: str = Form(""),
):
    exigir_plataforma(request)
    color_base = color_base or "#0f1b2d"
    if not _es_oscuro(color_base):
        return RedirectResponse("/plataforma?error=colorbase#sindicatos", status_code=303)
    # El CUIT del gremio es opcional, pero si viene tiene que ser el de una
    # persona jurídica con su verificador. Antes de leer ningún archivo.
    if _cuit_empresa_mal(cuit):
        return RedirectResponse("/plataforma?error=cuit#nuevo", status_code=303)
    contrato_leido = _leer_contrato(contrato)
    if contrato_leido == "invalido":
        return RedirectResponse("/plataforma?error=contrato#sindicatos", status_code=303)
    modulos_validos = [m for m in modulos_habilitados if m in MODULOS]
    slug = slugify(nombre)
    logo_datos, logo_mime, logo_flag = (None, "", "")
    if logo and logo.filename:
        logo_datos, logo_mime, logo_flag = _leer_logo(logo)
    firma_datos, firma_mime, firma_flag = (None, "", "")
    if firma and firma.filename:
        firma_datos, firma_mime, firma_flag = _leer_logo(firma, "firma")
    with db.get_session() as s:
        sind = Sindicato(
            nombre=nombre, descripcion=descripcion, slug=slug,
            cuit=cuit, direccion=direccion, mail=mail, telefonos=telefonos,
            autoridad=autoridad, cargo_autoridad=cargo_autoridad,
            logo=logo_flag, logo_datos=logo_datos, logo_mime=logo_mime,
            firma=firma_flag, firma_datos=firma_datos, firma_mime=firma_mime,
            color_primario=color_primario or "#152238",
            color_secundario=color_secundario or "#1a7a6b",
            color_acento=color_acento or "#b23a2e",
            color_base=color_base,
            color_destacado=color_destacado or "#E5188F",
            modulos_habilitados=modulos_validos,
            acepta_mail_declarado=acepta_mail_declarado,
            # Un valor fuera del catálogo de convenios no se guarda (D43).
            convenio_grilla=convenio_grilla if convenio_fichas.existe(convenio_grilla) else "",
        )
        if not _aplicar_contrato_y_clausula(request, sind, contrato_leido,
                                            clausula_confidencialidad):
            return RedirectResponse("/plataforma?error=clausula#sindicatos", status_code=303)
        s.add(sind); s.commit(); s.refresh(sind)
        sind_id = sind.id
    # Aportes de ley (jubilación, PAMI, obra social): mismo % en cualquier
    # recibo argentino en blanco, se autocargan para que el chequeo funcione
    # desde el primer recibo aunque todavía no haya ningún empleador cargado.
    db.crear_conceptos_universales(sind_id)
    return RedirectResponse("/plataforma", status_code=303)


def _es_oscuro(color_hex: str) -> bool:
    """La portada del trabajador pinta texto claro sobre --marca-base: si el
    sindicato carga un color de base que no es oscuro, el texto deja de
    contrastar. Luminancia percibida (0.299R+0.587G+0.114B); < 140/255 se
    considera oscuro -- umbral con margen, no el punto medio exacto."""
    h = (color_hex or "").lstrip("#")
    if len(h) != 6:
        return False
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return False
    luminancia = 0.299 * r + 0.587 * g + 0.114 * b
    return luminancia < 140


def _destinos_validos(s, destino_seccionales: list[str], sid: int,
                      alcance=None) -> list[int]:
    """Convierte los ids de seccional tildados en el form a int, descartando
    los que no sean de ESTE sindicato (ajenos o inventados) -- mismo criterio
    defensivo que el seccional_id del alta de trabajador.

    `alcance` (ver db.alcance_seccional) descarta además las que estén fuera
    del alcance de quien publica: Prensa de Córdoba no le publica a todo el
    país (decisión N10). None = sin recorte.

    Una lista VACÍA significa "a todas las seccionales", así que para alguien
    acotado hay que traducirla a su alcance explícito en vez de dejarla
    vacía: si no, un admin local publicaría a todo el sindicato sin tildar
    nada. Eso lo hace _destinos_de_publicacion."""
    ids_del_sindicato = {sec.id for sec in s.exec(
        select(Seccional).where(Seccional.sindicato_id == sid)).all()}
    resultado = []
    for valor in destino_seccionales:
        try:
            sec_id = int(valor)
        except (TypeError, ValueError):
            continue
        if sec_id in ids_del_sindicato and (alcance is None or sec_id in alcance):
            resultado.append(sec_id)
    return resultado


def _destinos_de_publicacion(request: Request, s, destino_seccionales: list[str],
                             sid: int) -> list[int]:
    """Los destinos de una Noticia o un Beneficio, ya recortados al alcance
    de quien publica.

    El caso que hay que atajar es el de la lista VACÍA, que en este modelo
    significa "a todas las seccionales": dejarla vacía para un admin local
    sería darle exactamente lo que el alcance le niega. Se la reemplaza por
    su alcance explícito."""
    alcance = _alcance_de(request)
    destinos = _destinos_validos(s, destino_seccionales, sid, alcance)
    if not destinos and alcance is not None:
        return sorted(alcance)
    return destinos


def _modulos_de(sid: int) -> set:
    """Módulos habilitados de un sindicato, para el contexto de portada/
    trabajador/admin (ver modulos.py). Set vacío si sid es 0/None."""
    if not sid:
        return set()
    return set(db.modulos_habilitados(sid))


def _exigir_modulo(sid: int, modulo: str) -> None:
    """403 si el sindicato no tiene ESE módulo habilitado. Esconder el botón
    en la UI no alcanza: la ruta tiene que rechazar igual (mismo criterio
    defensivo que _destinos_validos para seccionales ajenas)."""
    if not db.modulo_habilitado(sid, modulo):
        raise HTTPException(403, "Este módulo no está habilitado para tu sindicato.")


# ---------- Panel Sindical (docs/DASHBOARD.md) ----------
# Todos los endpoints: sesión de admin de sindicato + módulo "dashboard". El
# sindicato_id sale SIEMPRE de la cookie (exigir_sindicato) -- ninguna ruta
# acepta un sindicato_id por parámetro, ese es el aislamiento de tenant.

def _exigir_dashboard(request: Request) -> int:
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "dashboard")
    return sid


def _exigir_dashboard_detalle(request: Request) -> int:
    """Gate del explorador de datos (el detalle caso por caso). Hoy exige lo
    mismo que el resto del dashboard; cuando exista la diferenciación
    STD/PRO (excluyentes), el módulo PRO se chequea SOLO acá -- por eso el
    explorador no llama a _exigir_dashboard directo."""
    return _exigir_dashboard(request)


# Cupo del Panel Sindical: cuántos endpoints de agregados corren a la vez en
# este proceso. Cada refresco del panel dispara ~13 requests (static/panel_v2/) y el
# navegador solo cancela del lado del cliente: el servidor termina cada query
# igual. Sin cupo, una ráfaga de filtros ocupaba los 40 hilos del threadpool
# -- que comparten el login, la app del trabajador y todo lo demás -- y la app
# entera dejaba de responder (Pruebas, 2026-09-18). Con cupo, el panel se
# queda con como mucho DASHBOARD_CUPO hilos y el resto recibe un 503 rápido que
# el propio panel muestra. Es POR PROCESO (cada worker de uvicorn tiene el suyo).
# Los endpoints de detalle ("Ver") y el asistente quedan afuera a propósito:
# son una consulta puntual, no la ráfaga.
CUPO_PANEL = max(1, int(os.getenv("DASHBOARD_CUPO", "").strip() or 4))
CUPO_PANEL_ESPERA = float(os.getenv("DASHBOARD_CUPO_ESPERA", "").strip() or 2)
_cupo_panel_semaforo = threading.BoundedSemaphore(CUPO_PANEL)


@contextmanager
def _cupo_panel():
    """Toma un lugar del cupo o, pasados CUPO_PANEL_ESPERA segundos, rinde con
    503. Va DESPUÉS del chequeo de sesión y de la validación de filtros: un
    pedido sin sesión o mal formado no debe gastar un lugar."""
    if not _cupo_panel_semaforo.acquire(timeout=CUPO_PANEL_ESPERA):
        print(f"[E-SERVIDOR-03] cupo del panel agotado ({CUPO_PANEL})")
        raise ErrorApp("E-SERVIDOR-03")
    try:
        yield
    finally:
        _cupo_panel_semaforo.release()


def _filtros_dashboard(request: Request) -> dict:
    """Los filtros del Panel, con el alcance de seccional de quien pide YA
    impuesto (dashboard.imponer_alcance, bloque 4): los once endpoints de
    agregados, el explorador y el mapa lo heredan de acá, en un solo lugar."""
    try:
        f = dashboard.parsear_filtros(request.query_params)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return dashboard.imponer_alcance(f, _alcance_de(request))


@app.post("/admin/dashboard/asistente")
def dashboard_asistente(request: Request, cuerpo: dict = Body(default={})):
    """Asistente del Panel Sindical (docs/ASISTENTE_PANEL.md): una pregunta
    en lenguaje natural -> los filtros del panel + un resumen con los
    números reales. Mismo gate que el explorador (_exigir_dashboard_detalle):
    es una función PRO del Panel, no un módulo aparte. El modelo no ve filas
    ni genera SQL -- ver asistente.py."""
    sid = _exigir_dashboard_detalle(request)
    if not asistente.disponible():
        raise HTTPException(503, "El asistente no está configurado en este entorno.")
    if not isinstance(cuerpo, dict):
        cuerpo = {}
    pregunta = str(cuerpo.get("pregunta") or "").strip()
    if not pregunta:
        raise HTTPException(422, "Escribí una pregunta.")
    if len(pregunta) > asistente.MAX_PREGUNTA:
        raise HTTPException(422, f"La pregunta es demasiado larga (máximo "
                                 f"{asistente.MAX_PREGUNTA} caracteres).")
    filtros = cuerpo.get("filtros") if isinstance(cuerpo.get("filtros"), dict) else {}
    historial = cuerpo.get("historial") if isinstance(cuerpo.get("historial"), list) else []
    # Tope diario por sindicato: red de seguridad de costo, no de negocio.
    if db.consultas_asistente_hoy(sid) >= asistente.TOPE_DIARIO:
        raise HTTPException(429, f"El asistente llegó al tope de {asistente.TOPE_DIARIO} preguntas "
                                 f"por día de tu sindicato. Mañana vuelve a estar disponible; los "
                                 f"filtros del panel siguen funcionando a mano.")
    try:
        salida = asistente.responder(sid, pregunta, filtros, historial,
                                     alcance=_alcance_de(request))
    except asistente.ErrorModelo as e:
        print(f"[asistente] sindicato {sid}: {e}")
        raise ErrorApp("E-ASISTENTE-01")
    # Se registra todo lo que el modelo contestó, aplique o no (una
    # repregunta también cuenta para el tope y para el set de frases).
    uid = (sesion_actual(request, "sindicato") or {}).get("uid") or None
    db.registrar_consulta_asistente(sid, uid, pregunta, salida["respuesta"], salida["filtros"],
                                    salida["aplicar"], salida["uso"])
    return {"respuesta": salida["respuesta"], "filtros": salida["filtros"],
            "aplicar": salida["aplicar"], "afiliado": salida["afiliado"],
            "candidatos": salida["candidatos"], "filtros_pendientes": salida["filtros_pendientes"]}


@app.get("/admin/dashboard/kpis")
def dashboard_kpis(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return dashboard.kpis(sid, filtros)


@app.get("/admin/dashboard/serie-recibos")
def dashboard_serie_recibos(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return {"serie": dashboard.serie_recibos(sid, filtros)}


@app.get("/admin/dashboard/validacion")
def dashboard_validacion(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return dashboard.validacion(sid, filtros)


@app.get("/admin/dashboard/diferencias-empresa")
def dashboard_diferencias_empresa(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return {"empresas": dashboard.diferencias_empresa(sid, filtros)}


@app.get("/admin/dashboard/tramites-seccional")
def dashboard_tramites_seccional(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return dashboard.tramites_seccional(sid, filtros)


@app.get("/admin/dashboard/notificaciones")
def dashboard_notificaciones(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return dashboard.notificaciones(sid, filtros)


@app.get("/admin/dashboard/formato-semana")
def dashboard_formato_semana(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return {"semanas": dashboard.formato_semana(sid, filtros)}


@app.get("/admin/dashboard/seccionales-geo")
def dashboard_seccionales_geo(request: Request):
    """Las seccionales del tenant con sus indicadores, para el mapa del panel.

    Devuelve SOLO agregados: seis números por seccional más su domicilio.
    Ni una fila cruda ni un dato de una persona -- el mapa no es un explorador
    con otra cara. El `sindicato_id` sale de la cookie, como en todo el panel.

    Las que no tienen coordenadas viajan aparte, en `sin_ubicar`: el panel las
    cuenta en un aviso en vez de esconderlas, porque una seccional que no
    aparece en el mapa y tampoco en ningún lado es una seccional que nadie
    va a georreferenciar nunca.
    """
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        datos = dashboard.seccionales_geo(sid, filtros)
    # El enlace para ir a arreglarlo solo se ofrece a quien puede editar
    # seccionales: ver el mapa (sección "dashboard") y cargar una dirección
    # (sección "seccionales") son dos permisos distintos, y ofrecerle un
    # botón que le va a dar 403 es peor que no ofrecérselo.
    datos["puede_georreferenciar"] = "seccionales" in db.permisos_efectivos(_uid_sesion(request))
    return datos


@app.get("/admin/dashboard/semaforo")
def dashboard_semaforo(request: Request):
    sid = _exigir_dashboard(request)
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return dashboard.semaforo(sid, filtros)


@app.get("/admin/dashboard/consultas")
def dashboard_consultas(request: Request):
    sid = _exigir_dashboard(request)
    # Feature flag de plataforma: mientras el bot no clasifique por tema, el
    # carril entero no existe para afuera (404, no 403: no se revela nada).
    if not db.config_dashboard()["consultas_bot_habilitado"]:
        raise HTTPException(404, "No disponible.")
    filtros = _filtros_dashboard(request)
    with _cupo_panel():
        return {"temas": dashboard.consultas_por_tema(sid, filtros)}


@app.get("/admin/dashboard/explorador/{fuente}")
def dashboard_explorador(request: Request, fuente: str):
    sid = _exigir_dashboard_detalle(request)
    fuentes = {
        "recibos": dashboard.explorador_recibos,
        "tramites": dashboard.explorador_tramites,
        "consultas": dashboard.explorador_consultas,
        "notificaciones": dashboard.explorador_notificaciones,
    }
    if fuente not in fuentes:
        raise HTTPException(404, "Fuente desconocida.")
    if fuente == "consultas" and not db.config_dashboard()["consultas_bot_habilitado"]:
        raise HTTPException(404, "No disponible.")
    filtros = _filtros_dashboard(request)
    try:
        page, page_size = dashboard._paginacion(request.query_params)
    except ValueError as e:
        raise HTTPException(422, str(e))
    with _cupo_panel():
        return fuentes[fuente](sid, filtros, page, page_size)


@app.get("/admin/dashboard/detalle/recibo/{recibo_id}")
def dashboard_detalle_recibo(request: Request, recibo_id: int):
    """Modal "Ver" del explorador. La anonimización de un recibo NO enviado
    la hace dashboard.detalle_recibo en el servidor, no el frontend."""
    sid = _exigir_dashboard_detalle(request)
    d = dashboard.detalle_recibo(sid, recibo_id, _alcance_de(request))
    if not d:
        raise HTTPException(404, "Recibo inexistente.")
    return d


@app.get("/admin/reportes/lista")
def admin_reportes_lista(request: Request, cuil: str = "", nombre: str = "",
                         desde: str = "", hasta: str = "", resultado: str = "",
                         enviado: str = "", page: int = 1):
    """La pestaña Reportes: todos los recibos verificados del sindicato,
    enviados (identificados) y no enviados (anonimizados, y solo con la
    cláusula de confidencialidad firmada). Toda la privacidad vive en
    dashboard.listado_reportes, en el SQL."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "recibos")
    for fecha in (desde, hasta):
        if fecha and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            raise HTTPException(422, "Fecha inválida (AAAA-MM-DD).")
    filtros = {"cuil": cuil, "nombre": nombre, "desde": desde, "hasta": hasta,
               "resultado": resultado, "enviado": enviado}
    alcance = _alcance_de(request)
    return dashboard.listado_reportes(sid, filtros, alcance, page)


@app.get("/admin/reportes/recibo/{recibo_id}")
def admin_reportes_recibo(request: Request, recibo_id: int):
    """Modal "Ver" de Reportes: el recibo, anonimizado si no fue enviado."""
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "recibos")
    d = dashboard.detalle_reporte(sid, recibo_id, _alcance_de(request))
    if not d:
        raise HTTPException(404, "Recibo inexistente.")
    return d


@app.get("/admin/dashboard/detalle/tramite/{tramite_id}")
def dashboard_detalle_tramite(request: Request, tramite_id: int):
    sid = _exigir_dashboard_detalle(request)
    d = dashboard.detalle_tramite(sid, tramite_id, _alcance_de(request))
    if not d:
        raise HTTPException(404, "Trámite inexistente.")
    return d


@app.get("/admin/dashboard/detalle/notificaciones")
def dashboard_detalle_notificaciones(request: Request, dia: str, tipo: str,
                                      seccional_id: int = 0):
    sid = _exigir_dashboard_detalle(request)
    try:
        date.fromisoformat(dia)
    except ValueError:
        raise HTTPException(422, "'dia' tiene que ser una fecha AAAA-MM-DD.")
    if tipo not in dashboard.TIPOS_NOTIF:
        raise HTTPException(422, "'tipo' admite 'manual' o 'sistema'.")
    return {"notificaciones": dashboard.detalle_notificaciones_grupo(
        sid, dia, seccional_id or None, tipo, _alcance_de(request))}


@app.get("/admin/dashboard/detalle/notificacion/{notificacion_id}/destinatarios")
def dashboard_detalle_notif_destinatarios(request: Request, notificacion_id: int):
    """Último nivel del modal de notificaciones: quién la recibió y cuándo
    la leyó, persona por persona."""
    sid = _exigir_dashboard_detalle(request)
    d = dashboard.destinatarios_notificacion(sid, notificacion_id, _alcance_de(request))
    if d is None:
        raise HTTPException(404, "Notificación inexistente.")
    return d


@app.get("/admin/dashboard/detalle/consulta/{consulta_id}")
def dashboard_detalle_consulta(request: Request, consulta_id: int):
    sid = _exigir_dashboard_detalle(request)
    if not db.config_dashboard()["consultas_bot_habilitado"]:
        raise HTTPException(404, "No disponible.")
    d = dashboard.detalle_consulta(sid, consulta_id, _alcance_de(request))
    if not d:
        raise HTTPException(404, "Consulta inexistente.")
    return d


@app.get("/admin/dashboard/afiliados")
def dashboard_buscar_afiliados(request: Request, q: str = "", id: int = 0):
    """Buscador del filtro por afiliado (docs/ASISTENTE_PANEL.md §9): por
    nombre o CUIL, hasta 10 del padrón del PROPIO sindicato. Con `id`
    devuelve ese afiliado solo (para etiquetar el chip de un link con
    ?afiliado=). Gate del explorador: mirar a una persona es detalle."""
    sid = _exigir_dashboard_detalle(request)
    alcance = _alcance_de(request)
    if id:
        uno = dashboard.afiliado_por_id(sid, id, alcance)
        return {"items": [uno] if uno else []}
    return {"items": dashboard.buscar_afiliados(sid, q[:80], alcance=alcance)}


@app.get("/admin/dashboard/filtros")
def dashboard_catalogo_filtros(request: Request):
    """Catálogos para poblar los filtros: seccionales y empresas del tenant,
    categorías vistas en los recibos, y límites del slider de bruto
    (percentiles 1 y 99 del tenant, §4.3 -- se calculan en Fase 2 si hace
    falta afinar; por ahora min/max reales)."""
    sid = _exigir_dashboard(request)
    alcance = _alcance_de(request)
    with db.get_session() as s:
        # Un admin acotado no elige entre las otras seccionales (bloque 4).
        secc = [x for x in db.seccionales_del_sindicato(sid)
                if alcance is None or x["id"] in alcance]
        from sqlalchemy import text as _text
        categorias = [f[0] for f in s.execute(_text(
            "SELECT DISTINCT categoria FROM reciboverificado "
            "WHERE sindicato_id = :sid AND categoria != '' ORDER BY categoria"
        ), {"sid": sid}).all()]
    bruto_min, bruto_max = dashboard.limites_bruto(sid)
    return {
        "seccionales": secc,
        "empresas": [{"id": e["id"], "nombre": e["nombre"]}
                     for e in dashboard.catalogo_empresas(sid)],
        "categorias": categorias,
        "bruto_min": bruto_min, "bruto_max": bruto_max,
        "consultas_bot_habilitado": db.config_dashboard()["consultas_bot_habilitado"],
    }


def _leer_logo(archivo: UploadFile, perfil: str = "logo"):
    """Lee una imagen subida y devuelve (datos, mime, nombre_flag): siempre
    pasa por `imagenes.achicar` con el `perfil` que corresponda (logo,
    firma, publicacion), así lo que se guarda en la base ya viene achicado y
    en webp (el SVG solo en `logo`, tal cual). Extensión desconocida o
    archivo vacío devuelven (None, "", ""); una imagen que no sirve levanta
    ErrorImagen (400 / aviso en pantalla)."""
    import os
    ext = os.path.splitext(archivo.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"):
        return None, "", ""
    datos = archivo.file.read()
    if not datos:
        return None, "", ""
    r = _achicar_o_error(datos, perfil, archivo.filename)
    nueva = ".svg" if r["mime"] == imagenes.MIME_SVG else ".webp"
    return r["datos"], r["mime"], f"logo{nueva}"


CONTRATO_MIMES = {".pdf": "application/pdf", ".png": "image/png",
                  ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
CONTRATO_MAX_BYTES = 15 * 1024 * 1024


def _leer_contrato(archivo: UploadFile | None):
    """El contrato/convenio firmado con el sindicato: (datos, mime, nombre),
    None si no se subió nada, o "invalido" si el archivo no sirve (tipo que
    no es PDF ni imagen, vacío o de más de 15 MB). Bytes en la base, como el
    logo."""
    import os
    if not archivo or not archivo.filename:
        return None
    ext = os.path.splitext(archivo.filename)[1].lower()
    if ext not in CONTRATO_MIMES:
        return "invalido"
    datos = archivo.file.read()
    if not datos or len(datos) > CONTRATO_MAX_BYTES:
        return "invalido"
    return datos, CONTRATO_MIMES[ext], os.path.basename(archivo.filename)[:200]


def _aplicar_contrato_y_clausula(request: Request, sind: Sindicato, contrato_leido,
                                 aceptada: bool) -> bool:
    """Guarda el contrato (si vino) y el estado de la cláusula de
    confidencialidad. Devuelve False si se quiso marcar la cláusula sin que
    el sindicato tenga contrato cargado: la aceptación es la firma de ese
    documento, un tilde sin papel no le da a nadie los recibos anonimizados.

    Quién y cuándo se registran solo al PASAR a aceptada (editar la ficha
    otra vez no reescribe la fecha), y se borran al desmarcarla."""
    if contrato_leido:
        sind.contrato_datos, sind.contrato_mime, sind.contrato_nombre = contrato_leido
    if aceptada and not contrato_leido:
        # Sin contrato nuevo, «¿ya hay uno cargado?» se pregunta por su largo:
        # leer `sind.contrato_datos` traería el PDF entero (columna diferida).
        from sqlalchemy import func
        from sqlalchemy.orm import object_session
        largo = object_session(sind).exec(
            select(func.coalesce(func.octet_length(Sindicato.contrato_datos), 0))
            .where(Sindicato.id == sind.id)).one()
        if not largo:
            return False
    fila = _usuario_plataforma_de_sesion(request)
    quien = fila.usuario if fila else "generico"
    if aceptada and not sind.clausula_confidencialidad:
        sind.clausula_confidencialidad = True
        sind.clausula_aceptada_en = fechas.ahora_texto()
        sind.clausula_aceptada_por = quien
        db.registrar_log_plataforma("clausula_aceptada", quien, objetivo=sind.nombre,
                                    ip=_ip_de(request))
    elif not aceptada and sind.clausula_confidencialidad:
        sind.clausula_confidencialidad = False
        sind.clausula_aceptada_en = sind.clausula_aceptada_por = ""
        db.registrar_log_plataforma("clausula_quitada", quien, objetivo=sind.nombre,
                                    ip=_ip_de(request))
    return True


@app.get("/plataforma/sindicato/{sindicato_id}/contrato")
def plataforma_ver_contrato(request: Request, sindicato_id: int):
    """El contrato firmado, solo para plataforma (no es público como el logo)."""
    exigir_plataforma(request)
    with db.get_session() as s:
        sind = s.get(Sindicato, sindicato_id)
        if not sind or not sind.contrato_datos:
            raise HTTPException(404, "Sin contrato cargado.")
        # La cabecera va en latin-1: un nombre con tildes la rompería.
        nombre = re.sub(r"[^A-Za-z0-9._ -]", "_", sind.contrato_nombre or "contrato")
        return BinResponse(
            content=sind.contrato_datos,
            media_type=sind.contrato_mime or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{nombre}"',
                     "Cache-Control": "private, no-store"},
        )


@app.post("/plataforma/usuario")
def plataforma_alta_usuario(
    request: Request,
    sindicato_id: int = Form(...), usuario: str = Form(...),
    nombre: str = Form(""), clave_inicial: str = Form(...), mail: str = Form(""),
):
    exigir_plataforma(request)
    # El CUIL del primer admin nace acá: con su verificador, y antes de
    # escribir nada.
    if _cuil_mal(usuario):
        return RedirectResponse("/plataforma?error=cuil#admin", status_code=303)
    mail = (mail or "").strip()
    if mail and not correo.destino_valido(mail):
        return RedirectResponse("/plataforma?error=mail#admin", status_code=303)
    with db.get_session() as s:
        s.add(UsuarioSindicato(
            sindicato_id=sindicato_id, usuario=_norm_cuil(usuario), nombre=nombre,
            cuil=_norm_cuil(usuario),
            clave_hash=auth.hashear_clave(clave_inicial),
            debe_cambiar_clave=True,
            # Es el PRIMER usuario del sindicato: si no naciera Super Admin,
            # nadie podría entrar a crear las áreas ni los demás usuarios.
            es_super_admin=True,
        ))
        s.commit()
    db.sincronizar_por_cuil(sindicato_id, _norm_cuil(usuario))
    # Mail opcional del administrador (para entrar con Google): a la cuenta de
    # la persona, solo si todavía no tenía uno.
    db.guardar_mail_panel(_norm_cuil(usuario), mail, solo_si_vacio=True)
    return RedirectResponse("/plataforma", status_code=303)


def _modulos_tras_editar(actuales, tildados: list, ofrecidos: list) -> list:
    """Los módulos de un sindicato después de guardar su ficha. Solo cambian
    los que el formulario MOSTRÓ (`ofrecidos`, una casilla oculta por
    módulo): uno que no figuraba -- una pantalla abierta antes de que ese
    módulo existiera -- queda como estaba. Antes se reemplazaba la lista
    entera y así se perdió «Tu día» en La Bancaria (2026-10-24). Un
    formulario sin `ofrecidos` (de una versión anterior) no apaga nada."""
    ofrecidos, actuales = set(ofrecidos), [m for m in (actuales or []) if m in MODULOS]
    quedan = [m for m in actuales if m in tildados or not ofrecidos or m not in ofrecidos]
    return quedan + [m for m in tildados if m not in quedan]


@app.post("/plataforma/sindicato/editar")
async def plataforma_editar_sindicato(
    request: Request,
    id: int = Form(...), nombre: str = Form(...), descripcion: str = Form(""),
    cuit: str = Form(""), direccion: str = Form(""), mail: str = Form(""),
    telefonos: str = Form(""), autoridad: str = Form(""), cargo_autoridad: str = Form(""),
    color_primario: str = Form("#152238"), color_secundario: str = Form("#1a7a6b"),
    color_acento: str = Form("#b23a2e"), color_base: str = Form("#0f1b2d"),
    color_destacado: str = Form("#E5188F"),
    logo: UploadFile = File(None),
    firma: UploadFile = File(None),
    modulos_habilitados: list[str] = Form(default=[]),
    modulos_ofrecidos: list[str] = Form(default=[]),
    clausula_confidencialidad: bool = Form(False),
    acepta_mail_declarado: bool = Form(False),
    contrato: UploadFile = File(None),
    convenio_grilla: str | None = Form(None),
):
    exigir_plataforma(request)
    color_base = color_base or "#0f1b2d"
    if not _es_oscuro(color_base):
        return RedirectResponse("/plataforma?error=colorbase#sindicatos", status_code=303)
    contrato_leido = _leer_contrato(contrato)
    if contrato_leido == "invalido":
        return RedirectResponse("/plataforma?error=contrato#sindicatos", status_code=303)
    modulos_validos = [m for m in modulos_habilitados if m in MODULOS]
    with db.get_session() as s:
        sind = s.get(Sindicato, id)
        if sind:
            # Edición: el verificador se exige solo si el CUIT cambió (el de
            # un sindicato cargado antes puede no cumplirlo). Va antes de
            # tocar un solo campo del objeto.
            if _cuit_empresa_mal(cuit, guardado=sind.cuit):
                return RedirectResponse("/plataforma?error=cuit#nuevo", status_code=303)
            sind.nombre, sind.descripcion = nombre, descripcion
            sind.cuit, sind.direccion, sind.mail = cuit, direccion, mail
            sind.telefonos, sind.autoridad, sind.cargo_autoridad = telefonos, autoridad, cargo_autoridad
            sind.color_primario = color_primario or "#152238"
            sind.color_secundario = color_secundario or "#1a7a6b"
            sind.color_acento = color_acento or "#b23a2e"
            sind.color_base = color_base
            sind.color_destacado = color_destacado or "#E5188F"
            sind.modulos_habilitados = _modulos_tras_editar(
                sind.modulos_habilitados, modulos_validos, modulos_ofrecidos)
            sind.acepta_mail_declarado = acepta_mail_declarado
            # None = el formulario no traía el selector: no se toca. "" = Ninguno.
            # Un valor fuera del catálogo de convenios no se guarda (D43).
            if convenio_grilla is not None and (convenio_grilla == "" or convenio_fichas.existe(convenio_grilla)):
                sind.convenio_grilla = convenio_grilla
            if logo and logo.filename:
                datos, mime, flag = _leer_logo(logo)
                if datos:
                    sind.logo_datos, sind.logo_mime, sind.logo = datos, mime, flag
            if firma and firma.filename:
                datos, mime, flag = _leer_logo(firma, "firma")
                if datos:
                    sind.firma_datos, sind.firma_mime, sind.firma = datos, mime, flag
            if not _aplicar_contrato_y_clausula(request, sind, contrato_leido,
                                                clausula_confidencialidad):
                return RedirectResponse("/plataforma?error=clausula#sindicatos", status_code=303)
            s.add(sind); s.commit()
    return RedirectResponse("/plataforma", status_code=303)


@app.post("/plataforma/sindicato/borrar")
def plataforma_borrar_sindicato(request: Request, id: int = Form(...)):
    """Borra un sindicato y TODOS sus datos asociados (conceptos, fórmulas,
    reportes, trabajadores, admins). Operación destructiva."""
    exigir_plataforma(request)
    with db.get_session() as s:
        for c in s.exec(select(Concepto).where(Concepto.sindicato_id == id)).all(): s.delete(c)
        for f in s.exec(select(Formula).where(Formula.sindicato_id == id)).all(): s.delete(f)
        for r in s.exec(select(Reporte).where(Reporte.sindicato_id == id)).all(): s.delete(r)
        for t in s.exec(select(Trabajador).where(Trabajador.sindicato_id == id)).all(): s.delete(t)
        for u in s.exec(select(UsuarioSindicato).where(UsuarioSindicato.sindicato_id == id)).all(): s.delete(u)
        for ft in s.exec(select(db.FotoTema).where(db.FotoTema.sindicato_id == id)).all(): s.delete(ft)
        for sol in s.exec(select(db.SolicitudAfiliacion).where(db.SolicitudAfiliacion.sindicato_id == id)).all():
            for im in s.exec(select(db.SolicitudAfiliacionImagen).where(
                    db.SolicitudAfiliacionImagen.solicitud_id == sol.id)).all():
                s.delete(im)
            s.flush()
            s.delete(sol)
        for it in s.exec(select(db.AfiliacionIntento).where(db.AfiliacionIntento.sindicato_id == id)).all(): s.delete(it)
        db.eventos_borrar_del_sindicato(s, id)     # módulo Eventos (PLAN_EVENTOS.md)
        sind = s.get(Sindicato, id)
        if sind: s.delete(sind)
        s.commit()
    return RedirectResponse("/plataforma", status_code=303)


@app.get("/plataforma/admins/{sindicato_id}")
def plataforma_ver_admins(sindicato_id: int, request: Request):
    """Devuelve la lista de admins de un sindicato (para mostrar al clickear el número)."""
    exigir_plataforma(request)
    with db.get_session() as s:
        admins = s.exec(select(UsuarioSindicato).where(
            UsuarioSindicato.sindicato_id == sindicato_id)).all()
        return {"admins": [
            {"usuario": a.usuario, "nombre": a.nombre, "activo": a.activo}
            for a in admins]}


@app.get("/plataforma/trabajadores/{sindicato_id}")
def plataforma_ver_trabajadores(sindicato_id: int, request: Request):
    """Devuelve la lista de trabajadores empadronados en un sindicato (para
    mostrar al clickear el número, mismo patrón que plataforma_ver_admins)."""
    exigir_plataforma(request)
    with db.get_session() as s:
        return {"trabajadores": [
            {"cuil": t["cuil"], "nombre": t["nombre"],
             "activo": t["activo"], "registrado": t["registrado"]}
            for t in db.padron_del_sindicato(s, sindicato_id)]}


@app.post("/plataforma/reset-clave")
def plataforma_reset_clave(
    request: Request, tipo: str = Form(...), identificador: str = Form(...),
    clave_nueva: str = Form(...),
):
    """TRANSITORIO (para pruebas): el admin de plataforma cambia la clave de
    cualquier usuario. tipo = 'sindicato' (admin) o 'trabajador' (cuenta).
    ⚠️ Sacar o reemplazar por recuperación segura antes de producción."""
    exigir_plataforma(request)
    ident = _norm_cuil(identificador)
    hasheada = auth.hashear_clave(clave_nueva)
    with db.get_session() as s:
        if tipo == "sindicato":
            # La clave es de la persona (CuentaPanel): una para todos los
            # sindicatos en los que trabaja.
            u = s.exec(select(UsuarioSindicato).where(UsuarioSindicato.cuil == ident)).first()
            if u:
                # La escribió plataforma, no la persona: es transitoria y el
                # próximo ingreso al panel obliga a elegir una propia.
                db.fijar_clave_panel(ident, hasheada, debe_cambiar=True)
                return RedirectResponse("/plataforma?reset=ok", status_code=303)
        elif tipo == "trabajador":
            # Desde que la fila de la persona nace con el alta del padrón, un
            # CUIL sin clave YA tiene fila: ponerle una acá lo registra de
            # hecho, así que los empadronamientos tienen que quedar marcados
            # igual que si se hubiera registrado solo. Sin esto el KPI de
            # "Afiliados registrados" contaría de menos y nadie lo notaría.
            c = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == ident)).first()
            if c:
                era_nueva = not c.clave_hash
                c.clave_hash = hasheada; s.add(c)
                if era_nueva:
                    for t in s.exec(select(Trabajador).where(Trabajador.cuil == ident)).all():
                        t.registrado = True
                        s.add(t)
                s.commit()
                return RedirectResponse("/plataforma?reset=ok", status_code=303)
    return RedirectResponse("/plataforma?reset=nohay", status_code=303)


def _fecha_formulario(valor: str):
    """Una fecha que llega de un formulario: "" si vino en blanco, ISO si es
    una fecha (AAAA-MM-DD o DD/MM/AAAA) y None si no se entiende. Las dos
    fechas del padrón (PLAN_LISTAS_VALIDACIONES.md, D4) pasan por acá en las
    cinco puertas por las que entran, así una fecha ilegible se rechaza en
    la puerta y no se guarda como texto cualquiera."""
    return listas_mod.fecha_formulario(valor)


def _norm_cuil(cuil: str) -> str:
    return cuit.normalizar(cuil)


# ---- Dígito verificador en las puertas de alta (PLAN_CUIT_MOD11.md, D2) ----
# Se exige donde un número NACE en el sistema (altas, registro, carga masiva);
# donde se REFERENCIA uno que ya existe (los cuatro logins, el reset de clave,
# los criterios de notificación, los filtros) se busca tal cual, para que los
# CUIL sintéticos de los lotes -- que no cumplen el módulo 11 y quedan así --
# sigan pudiendo entrar. Estas funciones son el único punto de contacto de
# las rutas con `cuit.py`, y viven acá a propósito: en varias rutas (empleador,
# sindicato, registro de la empresa) el formulario trae un campo llamado
# `cuit` y esa variable local tapa el módulo.
#
# Cada una devuelve True si hay que FRENAR el número. Reglas comunes:
#   - `guardado`: en una edición, el número que la fila ya tenía. Si el que
#     llega es el mismo (comparado sin guiones ni espacios), no se exige nada:
#     reenviar un número viejo e inválido -- de un lote, o todavía sin
#     convertir -- no puede bloquear la edición de los otros campos. El
#     verificador se exige SOLO si el número cambió.
#   - `opcional`: un campo opcional vacío sigue siendo opcional.

def _identificador_mal(numero, de=None, guardado=None, opcional=False) -> bool:
    n = cuit.normalizar(numero)
    if not n:
        # Vacío de verdad: lo decide `opcional`. Pero un texto sin un solo
        # dígito ("abc") no es un campo vacío, es un número mal escrito, y
        # antes pasaba como vacío (QA, 2026-10-10).
        return (not opcional) or bool(str(numero or "").strip())
    if guardado is not None and n == cuit.normalizar(guardado):
        return False
    return not cuit.es_valido(n, de)


def _cuil_mal(numero, guardado=None) -> bool:
    """CUIL de una persona (afiliado, usuario del panel, usuario de plataforma)."""
    return _identificador_mal(numero, cuit.PERSONA, guardado)


def _cuit_mal(numero, guardado=None, opcional=False) -> bool:
    """CUIT de un empleador: persona jurídica O física (un monotributista con
    empleados tiene CUIT de persona), así que no restringe el tipo."""
    return _identificador_mal(numero, None, guardado, opcional)


def _cuit_empresa_mal(numero, guardado=None, opcional=True) -> bool:
    """CUIT de una persona jurídica (el del sindicato)."""
    return _identificador_mal(numero, cuit.EMPRESA, guardado, opcional)


def _fmt_fecha_ar(iso: str) -> str:
    """'AAAA-MM-DD' (lo que manda <input type=date>) -> 'DD/MM/AAAA'. None o
    formato inesperado -> lo devuelve tal cual (o vacío)."""
    if not iso:
        return ""
    partes = iso.split("-")
    if len(partes) == 3 and all(p.isdigit() for p in partes):
        a, m, d = partes
        return f"{d}/{m}/{a}"
    return iso


def _dni_de_cuil(cuil: str) -> str:
    """El DNI son los 8 dígitos del medio del CUIL (20-20279041-1 -> 20279041).
    Cadena vacía si el CUIL no tiene el largo esperado."""
    digitos = _norm_cuil(cuil)
    return digitos[2:10] if len(digitos) == 11 else ""


def _iniciales_sindicato(nombre: str) -> str:
    """Iniciales para el logo de respaldo cuando el sindicato no cargó uno
    (ej. "Unión Obrera Metalúrgica" -> "UOM"), hasta 3 letras."""
    letras = [p[0].upper() for p in (nombre or "").split() if p]
    return "".join(letras[:3]) or "?"


def _parsear_creada(creada: str):
    """Noticia.creada puede venir como "AAAA-MM-DD HH:MM" (formato actual) o
    "AAAA-MM-DD" (noticias cargadas antes de este cambio) -- probar los dos."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(creada, fmt)
        except (ValueError, TypeError):
            continue
    return None


def _antiguedad(creada: str) -> str:
    """"Hace 2 días" a partir de Noticia.creada. Sin dramatizar: si no se
    puede parsear, devuelve el valor tal cual."""
    dt = _parsear_creada(creada)
    if not dt:
        return creada or ""
    dias = (fechas.hoy() - dt.date()).days
    if dias <= 0:
        return "Hoy"
    if dias == 1:
        return "Ayer"
    if dias < 30:
        return f"Hace {dias} días"
    meses = dias // 30
    return f"Hace {meses} mes{'es' if meses != 1 else ''}"


def _fmt_fecha_hora_corta(creada: str) -> str:
    """"12/08 14:30" para la esquina de la tarjeta de noticia en el feed."""
    dt = _parsear_creada(creada)
    return dt.strftime("%d/%m %H:%M") if dt else (creada or "")


def _con_antiguedad(noticias: list) -> list:
    return [{**n, "antiguedad": _antiguedad(n["creada"]),
              "fecha_hora": _fmt_fecha_hora_corta(n["creada"])} for n in noticias]


def _texto_con_links(texto: str) -> str:
    """Escapa HTML y convierte URLs sueltas en links + saltos de línea en
    <br>, para el texto completo de una noticia (lo carga el admin, pero
    puede incluir URLs que sí queremos clickeables)."""
    import html
    import re
    escapado = html.escape(texto or "")
    con_links = re.sub(
        r"(https?://[^\s<]+)",
        r'<a href="\1" target="_blank" rel="noopener">\1</a>',
        escapado,
    )
    return con_links.replace("\n", "<br>")


@app.get("/ingresar", response_class=HTMLResponse)
def ingresar(request: Request):
    """Pantalla de login/registro del trabajador.

    Las provincias van en el contexto porque el registro pide el domicilio:
    la provincia es un desplegable con la lista canónica (db.PROVINCIAS_AR) y
    no un campo libre, así que nadie escribe "Bs As" y queda fuera de todo
    filtro por zona."""
    return templates.TemplateResponse("trabajador_login.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "provincias": db.PROVINCIAS_AR, "clave_minima": CLAVE_MINIMA,
        "google_activo": google_auth.configurado()})


def _abrir_sesion_trabajador(cuil: str, cuenta_id: int):
    """Abre la sesión del afiliado y devuelve la respuesta que lo lleva a la
    portada, o None si su CUIL ya no está en ningún sindicato activo. Es el
    bloque del login, sacado a una función para que el cambio de la clave
    temporal (que abre la sesión recién DESPUÉS de cambiarla) abra exactamente
    la misma."""
    sinds = db.sindicatos_de_cuil(cuil)
    if not sinds:
        return None
    token = auth.crear_sesion("trabajador", id_usuario=cuenta_id, sindicato_id=0, ident=cuil)
    db.registrar_acceso("trabajador", sindicato_id=sinds[0]["id"] if len(sinds) == 1 else None)
    # sindicato_id 0 = todavía no eligió; se define en /elegir o directo si hay uno solo
    resp = RedirectResponse("/app/inicio", status_code=303)
    set_cookie_segura(resp, COOKIE_TRABAJADOR, token)
    set_cookie_segura(resp, "cuil_trab", cuil)
    return resp


def _rehash_si_hace_falta(s, fila, clave: str) -> None:
    """Tras un login exitoso, pasa la clave guardada al costo vigente
    (PBKDF2 300.000) si estaba a otro. Misma sesión de base del login."""
    if fila is not None and auth.necesita_rehash(fila.clave_hash):
        fila.clave_hash = auth.hashear_clave(clave)
        s.add(fila)
        s.commit()


def _rehash_de_cuenta(modelo, id_, clave: str) -> None:
    """Igual, para los logins que no tienen sesión abierta en ese punto."""
    with db.get_session() as s:
        _rehash_si_hace_falta(s, s.get(modelo, id_), clave)


@app.post("/trabajador/login")
def trabajador_login(request: Request, cuil: str = Form(...), clave: str = Form(...)):
    if _login_bloqueado(request):
        return RedirectResponse("/ingresar?error=espera", status_code=303)
    cuil = _norm_cuil(cuil)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        if not cuenta or not auth.verificar_clave(clave, cuenta.clave_hash):
            _login_fallo(request)
            return RedirectResponse("/ingresar?error=login", status_code=303)
        _rehash_si_hace_falta(s, cuenta, clave)
        cuenta_id = cuenta.id   # capturar el id ANTES de cerrar la sesión
        temporal = bool(cuenta.clave_temporal)
    _login_ok(request)
    if temporal:
        # La puso el administrador del sindicato (PLAN_REGISTRO.md, D6): la
        # clave es correcta pero NO se abre sesión hasta que la persona elija la
        # suya. El token firmado dura 10 minutos y solo sirve para esa pantalla.
        token = auth.firmar_paso({"cuil": cuil}, minutos=10, proposito="cambio_clave")
        return RedirectResponse(f"/ingresar/cambiar-clave?token={token}", status_code=303)
    resp = _abrir_sesion_trabajador(cuil, cuenta_id)
    if resp is None:
        return RedirectResponse("/ingresar?error=sinsind", status_code=303)
    return resp


def _domicilio_distinto(persona, domicilio: dict) -> bool:
    """¿El domicilio que llegó dice algo distinto de lo que la fila ya tiene?

    Separado de la ruta porque de esto depende que un domicilio IDÉNTICO no
    toque la fila: reescribirlo igual le borraría las coordenadas (el alta no
    geocodifica, escribe `sin_geo`) y volvería a mandar a la cola de
    georreferenciación algo que ya estaba ubicado."""
    return any((getattr(persona, campo) or "").strip() != (domicilio.get(campo) or "").strip()
               for campo in ("calle", "numero", "piso_depto", "localidad",
                             "provincia", "codigo_postal"))


# ---- Registro en tres pasos (PLAN_REGISTRO.md, §4.1 y §4.2) ----
# Paso 1 `/iniciar` (CUIL/CUIT + captcha) -> paso 2 `/mail` (solo si hay que
# declarar uno) -> paso 3 el POST de siempre, con `token` y `codigo`. El estado
# entre pasos viaja en un token firmado (`auth.firmar_paso`, propósito
# "registro"): nunca en un campo oculto sin firmar ni en la cookie plana. La
# cuenta NO existe hasta el paso 3. Las rutas de la empresa son el espejo
# exacto: aislamiento total entre trabajador y empleador, a costa de repetir.
# Los helpers de abajo son lo único compartido y solo reciben el `tipo`.
_PROPOSITO_REGISTRO = "registro"


def _registro_error(status: int, error: str, mensaje: str) -> JSONResponse:
    """Un fallo del registro que no tiene código E-... propio ("no habilitado",
    "ya tiene cuenta", token vencido): `error` es la clave que el JS conoce."""
    return JSONResponse(status_code=status, content={
        "ok": False, "error": error, "mensaje": mensaje, "detail": mensaje})


def _contar_pedido(request: Request) -> None:
    """Un pedido de código que SALIÓ BIEN también suma al freno de la IP
    (QA-REG-04). Si solo contaran los fallos, desde una IP se podría mandar un
    mail por segundo a afiliados distintos, y averiguar quién está afiliado y
    la pista de su mail, sin llegar nunca a E-REGISTRO-05. Una persona real
    pide uno, dos a lo sumo, y `LOGIN_MAX_FALLOS` (10 por minuto) no la toca; el
    éxito FINAL (cuenta creada, clave cambiada, mail confirmado) hace
    `_login_ok` y limpia la cuenta."""
    _login_fallo(request, _intentos_registro)


def _registro_token_ok(token: str, tipo: str, numero: str) -> bool:
    """¿Es `token` un token de registro de ESTE tipo y de ESTE número? Es lo que
    permite saltear el captcha del paso 3 (un token de Turnstile sirve una sola
    vez y ya se resolvió en el paso 1). Un token de otro número o del otro tipo
    no vale ni para eso (QA-REG-01): si valiera, con un solo captcha resuelto se
    tantearía el padrón entero."""
    datos = auth.leer_paso(token, _PROPOSITO_REGISTRO) if token else None
    return bool(datos) and datos.get("tipo") == tipo and _norm_cuil(str(datos.get("id", ""))) == numero


def _mandar_codigo_registro(s, request: Request, tipo: str, identificador: str,
                            destino: str, origen_destino: str) -> int:
    """Código -> mail. Devuelve el id de la fila del código. `db.crear_codigo`
    aplica los cupos (por persona y por mail de destino) y levanta E-REGISTRO-03;
    acá se levanta E-REGISTRO-06 si el mail no salió (el código queda en la
    tabla igual: es traza, y cuenta para el cupo)."""
    fila, codigo = db.crear_codigo(s, tipo, identificador, _PROPOSITO_REGISTRO,
                                   destino, origen_destino, _ip_de(request))
    fila_id = fila.id
    s.commit()
    asunto, cuerpo = correo.texto_codigo_registro(codigo, db.CODIGO_VIGENCIA_MINUTOS)
    if not correo.enviar(destino, asunto, cuerpo):
        raise ErrorApp("E-REGISTRO-06")
    return fila_id


def _registro_iniciar_previo(request: Request, token_captcha: str) -> None:
    """Primera mitad del paso 1: freno por IP y captcha, ANTES de mirar nada.
    La segunda mitad (verificador, padrón, canal) vive en `_registro_iniciar`;
    el verificador lo llama cada ruta, que es la puerta (test_cuit_puertas)."""
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    if not captcha.verificar(token_captcha, _ip_de(request)):
        _login_fallo(request, _intentos_registro)
        raise ErrorApp("E-REGISTRO-01")


def _registro_iniciar(request: Request, tipo: str, numero: str):
    """Segunda mitad del paso 1, con el número ya normalizado y con el
    verificador comprobado (el tipo decide dónde se busca). Todo fallo cuenta
    para el freno de la IP."""
    es_trab = tipo == "trabajador"
    sinds = db.sindicatos_de_cuil(numero) if es_trab else db.sindicatos_de_cuit_empleador(numero)
    if not sinds:
        _login_fallo(request, _intentos_registro)
        return _registro_error(403, "nohabilitado", (
            "Tu CUIL no está habilitado en ningún sindicato todavía. Pedile a tu sindicato que te agregue."
            if es_trab else
            "Tu CUIT no está habilitado en ningún sindicato todavía. Pedile al sindicato que te agregue como empleador."))
    try:
        with db.get_session() as s:
            if es_trab:
                cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == numero)).first()
            else:
                cuenta = s.exec(select(CuentaEmpleador).where(CuentaEmpleador.cuit == numero)).first()
            if cuenta and cuenta.clave_hash:
                _login_fallo(request, _intentos_registro)
                return _registro_error(409, "yaexiste", (
                    "Ya tenés una cuenta con ese %s. Ingresá con tu clave." % ("CUIL" if es_trab else "CUIT")))
            if not correo.habilitado():
                # D9: el canal de mail apagado no frena el registro; la cuenta
                # nace nivel 1, como hasta ahora.
                _contar_pedido(request)
                return {"ok": True, "paso": "datos", "token": auth.firmar_paso(
                    {"id": numero, "tipo": tipo, "nivel_origen": "cuil_padron"},
                    proposito=_PROPOSITO_REGISTRO)}
            mail = (db.mail_padron_de(s, numero) if es_trab
                    else db.mail_padron_de_empresa(s, numero))
            if mail:
                codigo_id = _mandar_codigo_registro(s, request, tipo, numero, mail, "padron")
                _contar_pedido(request)
                return {"ok": True, "paso": "codigo", "pista": correo.pista(mail),
                        "token": auth.firmar_paso(
                            {"id": numero, "tipo": tipo, "codigo_id": codigo_id,
                             "origen": "mail_padron"},
                            proposito=_PROPOSITO_REGISTRO)}
            acepta = (db.acepta_mail_declarado(s, numero) if es_trab
                      else db.acepta_mail_declarado_empresa(s, numero))
            if not acepta:
                raise ErrorApp("E-REGISTRO-04")
            _contar_pedido(request)
            return {"ok": True, "paso": "mail", "token": auth.firmar_paso(
                {"id": numero, "tipo": tipo}, proposito=_PROPOSITO_REGISTRO)}
    except ErrorApp:
        _login_fallo(request, _intentos_registro)
        raise


def _registro_mail(request: Request, tipo: str, token: str, mail: str):
    """Paso 2: la persona declara un mail y se le manda el código. Solo vale
    un token de `/iniciar` que dijo `paso: mail` (trae el número y el TIPO, y
    nada más): sin el tipo, el `{id}` de un afiliado sin mail en el padrón
    serviría en el registro de la empresa con el mismo número (QA-REG-02)."""
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    datos = auth.leer_paso(token, _PROPOSITO_REGISTRO)
    if not datos or set(datos) != {"id", "tipo"} or datos["tipo"] != tipo:
        _login_fallo(request, _intentos_registro)
        return _registro_error(400, "paso", "La verificación venció. Empezá de nuevo.")
    numero = str(datos["id"])
    mail_ok = (mail or "").strip()
    if not correo.destino_valido(mail_ok):          # la única puerta de una dirección (QA-REG-06)
        _login_fallo(request, _intentos_registro)
        return _registro_error(422, "mail", "Escribí un mail válido.")
    try:
        with db.get_session() as s:
            acepta = (db.acepta_mail_declarado(s, numero) if tipo == "trabajador"
                      else db.acepta_mail_declarado_empresa(s, numero))
            if not acepta:
                raise ErrorApp("E-REGISTRO-04")
            codigo_id = _mandar_codigo_registro(s, request, tipo, numero, mail_ok, "declarado")
    except ErrorApp:
        _login_fallo(request, _intentos_registro)
        raise
    return {"ok": True, "paso": "codigo", "pista": correo.pista(mail_ok),
            "token": auth.firmar_paso(
                {"id": numero, "tipo": tipo, "codigo_id": codigo_id,
                 "origen": "mail_declarado", "mail": mail_ok},
                proposito=_PROPOSITO_REGISTRO)}


def _registro_confirmar(s, tipo: str, numero: str, token: str, codigo: str):
    """Paso 3, la parte del código. Devuelve (origen, mail_declarado, error):
    `error` es la clave del `?error=` a la que hay que redirigir, o "" si todo
    cerró; `origen` es el de `db.ORIGENES_NIVEL` que justifica el nivel.
    Con el canal de mail prendido exige un token con código; apagado, el token
    de `/iniciar` sin código (o ningún token) deja nacer la cuenta en nivel 1.
    El origen y el mail salen de la FILA del código, no del token, y la fila
    tiene que ser de este número y de este tipo. Se hace commit siempre,
    TAMBIÉN con "incorrecto", o el contador de intentos no avanza."""
    datos = auth.leer_paso(token, _PROPOSITO_REGISTRO) if token else None
    if datos is not None and (datos.get("tipo") != tipo
                              or _norm_cuil(str(datos.get("id", ""))) != numero):
        return "", "", "paso"
    con_codigo = datos is not None and "codigo_id" in datos
    if correo.habilitado() and not con_codigo:
        return "", "", "paso"
    if not con_codigo:
        return "cuil_padron", "", ""
    fila = s.get(db.CodigoVerificacion, datos["codigo_id"])
    if (not fila or fila.tipo != tipo or fila.identificador != numero
            or fila.proposito != _PROPOSITO_REGISTRO):
        return "", "", "codigo"
    resultado = db.verificar_codigo(s, fila.id, codigo)
    s.commit()
    if resultado != "ok":
        return "", "", "codigo"
    if fila.origen_destino == "padron":
        return "mail_padron", "", ""
    return "mail_declarado", fila.destino, ""


def _registro_nivel(s, cuenta, origen: str) -> None:
    """Deja a la cuenta recién creada en el nivel que acredita `origen`.
    `db.subir_nivel` solo SUBE, así que para el nivel 1 (`cuil_padron`, el del
    canal de mail apagado) no escribe nada: acá se deja asentado el origen, que
    es lo que el panel muestra como "CUIL en el padrón"."""
    if not db.subir_nivel(s, cuenta, origen) and not cuenta.nivel_origen:
        cuenta.nivel_origen = origen
        cuenta.nivel_actualizado = fechas.ahora_texto()
        s.add(cuenta)


@app.post("/trabajador/registro/iniciar")
def trabajador_registro_iniciar(request: Request, cuil: str = Form(""),
                                token_captcha: str = Form("", alias="cf-turnstile-response")):
    """Paso 1 del registro del afiliado. Contrato JSON:
    200 `{ok, paso: "datos"|"codigo"|"mail", token, pista?}`; 403 `nohabilitado`;
    409 `yaexiste`; errores con código (E-REGISTRO-01/03/04/05/06, E-IDENT-01)
    como `{detail, codigo}`. Todo fallo cuenta para el freno de la IP."""
    _registro_iniciar_previo(request, token_captcha)
    cuil = _norm_cuil(cuil)
    if _cuil_mal(cuil):
        _login_fallo(request, _intentos_registro)
        raise ErrorApp("E-IDENT-01")
    return _registro_iniciar(request, "trabajador", cuil)


@app.post("/trabajador/registro/mail")
def trabajador_registro_mail(request: Request, token: str = Form(""), mail: str = Form("")):
    """Paso 2 (solo si el padrón no tiene mail y el sindicato acepta uno
    declarado): manda el código al mail que la persona declara. Contrato JSON:
    200 `{ok, paso: "codigo", pista, token}`; 400 `paso` (token vencido);
    422 `mail`; E-REGISTRO-03/04/05/06 como `{detail, codigo}`."""
    return _registro_mail(request, "trabajador", token, mail)


@app.post("/trabajador/registro")
def trabajador_registro(request: Request, cuil: str = Form(...), clave: str = Form(...),
                         nombre: str = Form(""),
                         apellidos: str = Form(""), nombres: str = Form(""),
                         provincia: str = Form(""), localidad: str = Form(""),
                         calle: str = Form(""), numero: str = Form(""),
                         piso_depto: str = Form(""), codigo_postal: str = Form(""),
                         telefono: str = Form(""), mail: str = Form(""),
                         fecha_nacimiento: str = Form(""),
                         token: str = Form(""), codigo: str = Form(""),
                         token_captcha: str = Form("", alias="cf-turnstile-response")):
    """Crea la cuenta del afiliado y, con ella, sus datos personales. Es el
    PASO 3 del registro (PLAN_REGISTRO.md §4.1): llega con el `token` firmado
    de `/trabajador/registro/iniciar` (o `/mail`) y el `codigo` que la persona
    recibió por mail. La cuenta nace con el nivel que acredita ese camino
    (`mail_padron` o `mail_declarado` = 2); con el canal de mail apagado, o sin
    token (cliente viejo), sigue como siempre y nace nivel 1 `cuil_padron`.

    **El campo `mail` ya NO se escribe desde el registro**: la pantalla dejó de
    pedirlo (el mail se confirma en el paso 2, no se tipea dos veces) y el del
    padrón es del sindicato. Si la persona declaró uno, va a
    `mail_declarado` (confirmado), nunca a `mail`. El parámetro se queda en la
    firma para que sea idéntica a la del perfil (`test_datos_personales.py`).

    **Pide exactamente los mismos campos que el perfil** (nombre, domicilio,
    teléfono y mail), y con la misma marca de obligatorio y opcional. Antes
    pedía solo el domicilio: el afiliado se registraba, entraba, abría "Tu
    perfil" y se encontraba con un formulario que no había visto nunca y con
    campos que nadie le había pedido. Son el mismo dato y se cargan en el
    mismo lugar -- la única diferencia es el momento.

    **Se le piden provincia y localidad, y nada más es obligatorio** (decisión
    de Sd, 2026-09-13; geo.OBLIGATORIOS_AFILIADO). El alta es el único momento
    en que se le puede preguntar algo a todo el mundo, y sin esos dos campos
    el sindicato no puede agrupar a su gente por zona; pedirle además la
    altura y que confirme un globo en el mapa, en cambio, es perder gente en
    la puerta. Los campos finos se muestran igual, marcados "opcional", y el
    mapa queda para el perfil.

    **El domicilio se guarda como un bloque, no campo por campo.** Si lo que
    la persona escribe es distinto de lo que el sindicato tenía, reemplaza al
    anterior COMPLETO; si es idéntico, la fila no se toca. La primera versión
    fusionaba campo por campo y el resultado era peor que cualquiera de las
    dos fuentes: alguien que declaraba vivir en La Plata terminaba con la
    calle que el padrón tenía de Rafaela, o sea una dirección que no existe en
    ninguna parte. Un domicilio es UN dato, no seis.
    Y manda la persona, no el padrón: es su dirección, la está declarando
    ahora, y el perfil ya la deja cambiarla un minuto después -- pedirle dos
    campos obligatorios para después descartarlos sería un formulario que
    miente. Lo que el padrón tenía queda igual solo si la persona no cambió
    nada.

    **Un campo en blanco no borra lo que el sindicato ya tenía.** El nombre,
    el teléfono y el mail vienen prellenados vacíos (el formulario no puede
    mostrar lo que el padrón sabe de un CUIL sin que cualquiera pueda
    averiguarlo tipeando CUILes ajenos), así que dejarlos vacíos significa
    "no lo completé", no "no tengo". En el perfil es al revés: ahí sí se ve
    lo cargado y borrarlo es una decisión.

    **Acá no se geocodifica.** Es la misma regla del alta masiva: una llamada
    a un servicio ajeno en el camino del registro es el peor lugar para
    esperar ocho segundos, y el afiliado no tiene por qué pagar con su alta
    que Nominatim esté lento. Las filas quedan `sin_geo` con localidad
    cargada, que es exactamente lo que "Georreferenciar pendientes" procesa
    después.
    """
    # Freno y captcha ANTES de mirar el padrón (PLAN_REGISTRO.md, etapa 1): las
    # respuestas de este registro revelan si un CUIL está afiliado, y sin esto
    # son una enumeración gratis. Cada registro que no crea la cuenta cuenta
    # como fallo de la IP; el que la crea limpia la tabla.
    if _login_bloqueado(request, _intentos_registro):
        return RedirectResponse("/ingresar?error=espera_registro", status_code=303)
    cuil = _norm_cuil(cuil)
    # Con un token válido del paso 1 PARA ESTE CUIL el captcha ya se resolvió
    # ahí (un token de Turnstile sirve una sola vez); sin él, esta es la única
    # puerta y se exige. El número del token se compara ANTES de mirar nada
    # (QA-REG-01): un token de otro CUIL es "sin token".
    if not _registro_token_ok(token, "trabajador", cuil):
        if not captcha.verificar(token_captcha, _ip_de(request)):
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar?error=captcha", status_code=303)
        if correo.habilitado():
            # Con el canal prendido no hay cuenta sin código, así que lo que
            # falta (el token) corta ANTES de consultar el padrón: si no, el
            # redirect distinguiría afiliados de ajenos (`paso` / `nohabilitado`).
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar?error=paso", status_code=303)
    # Primero que el número exista de verdad (verificador de AFIP) y recién
    # después se lo busca en el padrón: un número que no pasa el módulo 11 no
    # es de nadie, y decirle "no estás habilitado" a quien tipeó mal un dígito
    # lo manda a reclamarle al sindicato por algo que es un error de tipeo.
    if _cuil_mal(cuil):
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar?error=cuil", status_code=303)
    # El domicilio se valida ANTES de mirar el padrón y cuenta como fallo: si
    # el redirect `domicilio` saliera solo para quien está afiliado, mandar
    # CUILes sin provincia enumeraría el padrón sin frenarse nunca (QA, etapa 1).
    if geo.faltan_campos({"provincia": provincia, "localidad": localidad}):
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar?error=domicilio", status_code=303)
    # La fecha de nacimiento es opcional (PLAN_LISTAS_VALIDACIONES.md, D4),
    # pero si vino tiene que ser una fecha; se mira acá, antes del padrón,
    # por la misma razón que el domicilio.
    f_nacimiento = _fecha_formulario(fecha_nacimiento)
    if f_nacimiento is None:
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar?error=fecha", status_code=303)
    # La clave mínima, ANTES de consumir el código (QA-REG-07): el mismo piso que
    # la recuperación y el cambio de clave temporal. La pantalla ya lo pide con
    # `minlength`; esto es para quien arma el POST a mano.
    if len(clave) < CLAVE_MINIMA:
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar?error=clave", status_code=303)
    # Validar que el CUIL esté empadronado en al menos un sindicato
    sinds = db.sindicatos_de_cuil(cuil)
    if not sinds:
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar?error=nohabilitado", status_code=303)
    domicilio = geo.campos_para_guardar(
        {"calle": calle, "numero": numero, "piso_depto": piso_depto,
         "localidad": localidad, "provincia": provincia, "codigo_postal": codigo_postal},
        precision="sin_geo")
    with db.get_session() as s:
        # La fila de la persona puede existir ya (la crea el alta del padrón)
        # con `clave_hash` vacío: eso es "está en el padrón y todavía no
        # eligió clave". Lo que no puede repetirse es la CLAVE -- si ya la
        # tiene, esto es un alta duplicada.
        persona = db.asegurar_cuenta(s, cuil)
        if persona.clave_hash:
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar?error=yaexiste", status_code=303)
        origen, mail_declarado, error = _registro_confirmar(s, "trabajador", cuil, token, codigo)
        if error:
            _login_fallo(request, _intentos_registro)
            return RedirectResponse(f"/ingresar?error={error}", status_code=303)
        persona.clave_hash = auth.hashear_clave(clave)
        # Cada `None` es "no lo toques": el domicilio idéntico no se reescribe
        # (ver `_domicilio_distinto`), y el teléfono o el mail en blanco
        # significan "no lo completé", no "bórralo".
        db.guardar_datos_personales(
            s, cuil, nombre=nombre, apellidos=apellidos, nombres=nombres,
            domicilio=domicilio if _domicilio_distinto(persona, domicilio) else None,
            telefono=telefono if telefono.strip() else None,
            fecha_nacimiento=f_nacimiento or None)
        if mail_declarado:
            persona.mail_declarado = mail_declarado
            persona.mail_declarado_confirmado = fechas.ahora_texto()
        _registro_nivel(s, persona, origen)
        s.add(persona)
        # marcar los empadronamientos como registrados
        for t in s.exec(select(Trabajador).where(Trabajador.cuil == cuil)).all():
            t.registrado = True
            s.add(t)
        s.commit()
    _login_ok(request, _intentos_registro)
    token = auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil)
    resp = RedirectResponse("/app/inicio", status_code=303)
    set_cookie_segura(resp, COOKIE_TRABAJADOR, token)
    set_cookie_segura(resp, "cuil_trab", cuil)
    return resp


def _grilla_convenio_disponible(sid: int) -> bool:
    """La pestaña «Grilla salarial y convenio» existe solo con el módulo
    prendido Y un convenio asignado que exista (D43)."""
    return bool(sid and db.modulo_habilitado(sid, "grilla_convenio")
                and convenio_fichas.existe(db.convenio_grilla_de(sid)))


def _afiliar_disponible(sid: int, cuil: str, modulos: set) -> bool:
    """La pestaña «Afiliar» (y su acceso en la portada) existe solo para un
    delegado de un sindicato con el módulo `afiliacion_online` prendido: la
    misma regla con que `GET /api/app/afiliar/estado` contesta 200."""
    return bool("afiliacion_online" in modulos and db.afil_es_delegado(cuil, sid))


@app.get("/app", response_class=HTMLResponse)
def app_trabajador(request: Request):
    """La app del trabajador. Si está en varios sindicatos y no eligió, muestra el selector."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        return RedirectResponse("/ingresar", status_code=303)

    sinds = db.sindicatos_de_cuil(cuil)
    elegido = request.cookies.get("sind_elegido", "")

    # Determinar el sindicato activo
    sid_activo = None
    if len(sinds) == 1:
        sid_activo = sinds[0]["id"]
    elif elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                sid_activo = sd["id"]

    if sid_activo:
        marca = db.marca_sindicato(sid_activo)
        credencial = db.credencial_de(cuil, sid_activo) or {}
        codigo_cred = credencial.get("codigo")
        contexto = {
            "request": request, "sindicato": marca["nombre"], "marca": marca,
            "marca_plataforma": db.marca_plataforma(),
            "iniciales": _iniciales_sindicato(marca["nombre"]),
            "cuil": cuil, "nombre_trab": db.nombre_trabajador(cuil, sid_activo),
            "documento": _dni_de_cuil(cuil),
            "codigo_credencial": codigo_cred,
            "vigencia_credencial": _fmt_fecha_ar(credencial.get("vigencia")),
            "filigrana": filigrana_svg(marca["nombre"], marca["color_secundario"], marca["color_acento"]),
            "semaforo_guardado": db.semaforo_guardado(cuil, sid_activo),
            "noticias": _con_antiguedad(db.noticias_vigentes(
                sid_activo, seccional_id=db.seccional_de_trabajador(cuil, sid_activo))),
            "modulos": _modulos_de(sid_activo),
            "encuestas_ayuda": encuestas.AYUDA_POR_TIPO,
            "tiene_foto_perfil": db.tiene_foto_trabajador(cuil),
            "tramites_novedades": db.contar_tramites_con_novedades(cuil, sid_activo),
            "apariencia": db.apariencia_de(sid_activo, cuil),
            "grilla_convenio_disponible": _grilla_convenio_disponible(sid_activo),
            "afiliar_disponible": _afiliar_disponible(sid_activo, cuil, _modulos_de(sid_activo)),
        }
        # El QR (y la verificación pública que hay detrás) solo tiene sentido
        # una vez que el sindicato generó el código real de la credencial.
        if codigo_cred:
            svg, vence_en = _qr_credencial(request, cuil, sid_activo, codigo_cred)
            contexto["qr_credencial"] = svg
            contexto["qr_vence_en"] = vence_en
        return templates.TemplateResponse("trabajador.html", contexto)
    # Varios y no eligió → selector
    return templates.TemplateResponse("elegir_sindicato.html", {
        "request": request, "sindicatos": sinds, "marca_plataforma": db.marca_plataforma(),
    })


@app.get("/app/inicio", response_class=HTMLResponse)
def app_portada(request: Request):
    """Portada del trabajador: pantalla de bienvenida con accesos rápidos.
    No reemplaza /app (Tu Recibo, sigue intacta) -- misma resolución de
    sindicato activo, landing previa a la que apuntan login/registro/elegir."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        return RedirectResponse("/ingresar", status_code=303)

    sinds = db.sindicatos_de_cuil(cuil)
    elegido = request.cookies.get("sind_elegido", "")

    sid_activo = None
    if len(sinds) == 1:
        sid_activo = sinds[0]["id"]
    elif elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                sid_activo = sd["id"]

    if sid_activo:
        marca = db.marca_sindicato(sid_activo)
        credencial = db.credencial_de(cuil, sid_activo) or {}
        nombre_trab = db.nombre_trabajador(cuil, sid_activo)
        seccional_id = db.seccional_de_trabajador(cuil, sid_activo)
        apariencia = db.apariencia_de(sid_activo, cuil)
        return templates.TemplateResponse("portada.html", {
            "request": request, "sindicato": marca["nombre"], "marca": marca,
            "apariencia": apariencia,
            "foto_portada": _url_foto_portada(sid_activo, apariencia["tema"]),
            # Cuánto color muestran las fotos de noticias y beneficios en la
            # tapa y el carrusel (fotos_tema.SATURACIONES, 2026-10-29).
            "sat_publicaciones": db.saturacion_publicaciones_de(sid_activo, apariencia["tema"]),
            "marca_plataforma": db.marca_plataforma(),
            "cuil": cuil, "nombre_trab": nombre_trab,
            "primer_nombre": nombre_persona.primer_nombre(nombre_trab) or "Trabajador",
            "iniciales": _iniciales_sindicato(marca["nombre"]),
            "credencial_generada": bool(credencial.get("codigo")),
            "documento": _dni_de_cuil(cuil),
            "perfil": db.perfil_trabajador(cuil, sid_activo),
            "provincias": db.PROVINCIAS_AR,
            # "Mi seccional": la asigna el sindicato y el afiliado solo la
            # lee, así que viaja en el contexto y no por un endpoint. None
            # cuando todavía no le asignaron ninguna -- que no es un error,
            # es un estado normal y la pantalla lo dice con todas las letras.
            "mi_seccional": (db.seccional_del_sindicato(sid_activo, seccional_id)
                             if seccional_id else None),
            "etiquetas_precision": geo.ETIQUETAS_PRECISION,
            "tiene_foto_perfil": db.tiene_foto_trabajador(cuil),
            # Lo que la tarjeta principal de la portada dice de verdad:
            # cuántos recibos verificó este año y cómo salió el último.
            "recibos_resumen": db.resumen_recibos_trabajador(cuil, sid_activo),
            "noticias": _con_antiguedad(db.noticias_vigentes(sid_activo, seccional_id=seccional_id, limite=3)),
            "beneficios": db.beneficios_vigentes(sid_activo, seccional_id=seccional_id),
            "notificaciones_no_leidas": db.contar_notificaciones_no_leidas(cuil, sid_activo),
            "tramites_novedades": db.contar_tramites_con_novedades(cuil, sid_activo),
            "encuestas_pendientes": db.contar_encuestas_pendientes(cuil, sid_activo)
                                    if "encuestas" in _modulos_de(sid_activo) else 0,
            "modulos": _modulos_de(sid_activo),
            "grilla_convenio_disponible": _grilla_convenio_disponible(sid_activo),
            "afiliar_disponible": _afiliar_disponible(sid_activo, cuil, _modulos_de(sid_activo)),
            # Tarjeta no bloqueante "Confirmá tu mail" para las cuentas de nivel 1.
            "aviso_mail": _aviso_mail_de(cuil),
            "version": VERSION_TRABAJADOR, "fecha_version": FECHA_VERSION,
        })
    # Varios y no eligió → selector (mismo criterio que /app)
    return templates.TemplateResponse("elegir_sindicato.html", {
        "request": request, "sindicatos": sinds, "marca_plataforma": db.marca_plataforma(),
    })


def _sindicato_activo_trabajador(request: Request, cuil: str):
    """El sindicato activo del afiliado: el único que tiene, o el que eligió
    (cookie `sind_elegido`, validada contra los suyos). None si tiene varios
    y no eligió."""
    sinds = db.sindicatos_de_cuil(cuil)
    if len(sinds) == 1:
        return sinds[0]["id"]
    elegido = request.cookies.get("sind_elegido", "")
    return next((sd["id"] for sd in sinds if str(sd["id"]) == elegido), None)


@app.get("/api/tu-dia")
def api_tu_dia(request: Request):
    """«Tu día» (docs/chat/2026-10-24-pedido-tu-dia.md): el clima de su
    localidad, la hora de Buenos Aires y los ítems que rotan, según lo que
    prendió su sindicato (`tu_dia.py`, `tu_dia_fuentes.py`). Lo pide el
    navegador DESPUÉS de dibujar la portada. Sesión del afiliado y módulo
    `tu_dia`; el sindicato sale de la sesión, nunca de un parámetro. Un
    servicio de afuera que falla deja su pieza en null, nunca un 500. La
    respuesta no trae coordenadas."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(401, "Sin sesión")
    sid = _sindicato_activo_trabajador(request, cuil)
    if not sid:
        raise HTTPException(403, "Elegí tu sindicato")
    _exigir_modulo(sid, "tu_dia")
    config = tu_dia.config_efectiva(db.tu_dia_de(sid))
    perfil = db.perfil_trabajador(cuil, sid) or {}
    sec_id = db.seccional_de_trabajador(cuil, sid)
    seccional = db.seccional_del_sindicato(sid, sec_id) if sec_id else None
    lat, lon, localidad = tu_dia_fuentes.ubicacion(perfil, seccional)
    clima = tu_dia_fuentes.clima(lat, lon) if lat is not None else None
    if clima:
        clima["localidad"] = localidad
        clima["fuente"] = tu_dia_fuentes.ATRIBUCION_CLIMA
        clima["url"] = tu_dia_fuentes.URL_CLIMA
    hoy = fechas.hoy()
    dolar = tu_dia_fuentes.dolar_oficial() if "mercados" in config["rubros"] else None
    persona = db.cumple_de(cuil)
    cumple = None
    if tu_dia.es_cumple(persona.get("fecha_nacimiento"), hoy) and persona.get("cumple_visto") != str(hoy.year):
        cumple = {"nombre": nombre_persona.primer_nombre(persona.get("nombre"))}
    return JSONResponse({
        "hora_ba": fechas.ahora().isoformat(timespec="seconds"),
        "intervalo": config["intervalo"],
        "clima": clima,
        # Las alertas del SMN no tienen una fuente estable todavía: el lugar
        # está en la franja y queda apagado (decisión de SDN, 2026-10-24).
        "alerta": None,
        "items": tu_dia.armar_items(config, hoy, dolar),
        "cumple": cumple,
    }, headers={"Cache-Control": "no-store"})


@app.post("/api/tu-dia/cumple-visto")
def api_tu_dia_cumple_visto(request: Request):
    """El saludo de cumpleaños se ve una sola vez: el navegador avisa apenas
    lo muestra y la cuenta guarda el año."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(401, "Sin sesión")
    db.marcar_cumple_visto(cuil, str(fechas.hoy().year))
    return JSONResponse({"ok": True})


# ---------- Confirmar el mail de una cuenta ya registrada (PLAN_REGISTRO.md, D10 y §4.6) ----------
# Las cuentas creadas antes del registro por mail quedaron en nivel 1. La portada
# les muestra una tarjeta NO bloqueante que lleva acá; con el código la cuenta
# pasa a nivel 2. Exige la sesión de trabajador y toma el CUIL de ella, nunca de
# un campo del formulario.


def _aviso_mail_de(cuil: str) -> bool:
    """¿Va la tarjeta de confirmar el mail en la portada? Solo para el nivel 1 y
    solo si el canal de mail está prendido: sin canal no habría cómo confirmar."""
    if not correo.habilitado():
        return False
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        return bool(cuenta) and (cuenta.nivel_fiabilidad or 1) == 1


def _texto_codigo_confirmacion(codigo: str, minutos: int) -> tuple[str, str]:
    """(asunto, cuerpo) del mail que confirma el mail de una cuenta existente.
    Mismo criterio que correo.py: sin nombre de la persona y sin enlaces."""
    asunto = f"Tu código para confirmar tu mail en Colm3na: {codigo}"
    cuerpo = (
        f"Tu código para confirmar tu mail en Colm3na es:\n\n"
        f"    {codigo}\n\n"
        f"Ingresalo en la pantalla donde lo pediste. Vence en {minutos} minutos.\n\n"
        f"Si no lo pediste vos, ignorá este mensaje: tu cuenta no cambia.\n\n"
        f"Colm3na"
    )
    return asunto, cuerpo


@app.get("/app/confirmar-mail", response_class=HTMLResponse)
def confirmar_mail_pagina(request: Request):
    """Pantalla de dos pasos (mail -> código) para subir la cuenta a nivel 2."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        return RedirectResponse("/ingresar", status_code=303)
    sid = sindicato_activo_trabajador(request)
    if not sid:
        return RedirectResponse("/app/inicio", status_code=303)
    marca = db.marca_sindicato(sid)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        nivel = (cuenta.nivel_fiabilidad or 1) if cuenta else 1
        pista = correo.pista(db.mail_padron_de(s, cuil))
        acepta_declarado = db.acepta_mail_declarado(s, cuil)
    return templates.TemplateResponse("confirmar_mail.html", {
        "request": request, "sindicato": marca["nombre"], "marca": marca,
        "marca_plataforma": db.marca_plataforma(),
        "canal": correo.habilitado(), "ya_confirmado": nivel >= 2,
        "pista": pista, "acepta_declarado": acepta_declarado})


@app.post("/app/confirmar-mail/iniciar")
def confirmar_mail_iniciar(request: Request, mail: str = Form("")):
    """Manda el código: al mail del padrón si el sindicato cargó uno; si no, y el
    sindicato acepta el declarado, al que escribió la persona. Si no hay a dónde
    mandarlo, lo dice: el camino es pedirle al sindicato que cargue el mail."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(403, "No autorizado")
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    if not correo.habilitado():
        raise ErrorApp("E-REGISTRO-06")
    mail = (mail or "").strip()
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        if not cuenta:
            raise HTTPException(403, "No autorizado")
        if (cuenta.nivel_fiabilidad or 1) >= 2:
            return JSONResponse({"paso": "listo", "mensaje": "Tu cuenta ya tiene el mail confirmado."})
        destino = db.mail_padron_de(s, cuil)
        origen = "padron"
        if not destino:
            if not (db.acepta_mail_declarado(s, cuil) and mail):
                return JSONResponse({"paso": "sindicato", "mensaje":
                    "Tu sindicato todavía no tiene un mail tuyo cargado. Pedile que lo cargue "
                    "y volvé a intentar."})
            if not correo.destino_valido(mail):         # la única puerta (QR-6)
                raise HTTPException(400, "Escribí un mail válido.")
            destino, origen = mail, "declarado"
        fila, codigo = db.crear_codigo(s, "trabajador", cuil, "confirmacion", destino, origen,
                                       _ip_de(request))
        s.commit()          # el pedido cuenta para el cupo aunque el mail no salga
        codigo_id = fila.id
    asunto, cuerpo = _texto_codigo_confirmacion(codigo, db.CODIGO_VIGENCIA_MINUTOS)
    if not correo.enviar(destino, asunto, cuerpo):
        raise ErrorApp("E-REGISTRO-06")
    _contar_pedido(request)
    return JSONResponse({
        "paso": "codigo", "pista": correo.pista(destino),
        "token": auth.firmar_paso({"cuil": cuil, "codigo_id": codigo_id},
                                  proposito="confirmar_mail")})


@app.post("/app/confirmar-mail")
def confirmar_mail(request: Request, token: str = Form(""), codigo: str = Form("")):
    """Verifica el código y sube la cuenta a nivel 2 (`mail_padron` o
    `mail_declarado`). El mail declarado va a `mail_declarado`; `mail` es del
    sindicato y esta ruta NUNCA lo escribe."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(403, "No autorizado")
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    d = auth.leer_paso(token, "confirmar_mail")
    if not d or d.get("cuil") != cuil:          # un token de otra persona no sirve
        raise ErrorApp("E-REGISTRO-02")
    with db.get_session() as s:
        fila = s.get(db.CodigoVerificacion, d.get("codigo_id") or 0)
        if (not fila or fila.tipo != "trabajador" or fila.proposito != "confirmacion"
                or fila.identificador != cuil):
            raise ErrorApp("E-REGISTRO-02")
        resultado = db.verificar_codigo(s, fila.id, codigo)
        s.commit()          # también tras "incorrecto": el intento tiene que contar
        if resultado != "ok":
            _login_fallo(request, _intentos_registro)
            raise ErrorApp("E-REGISTRO-02")
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        if not cuenta:
            raise ErrorApp("E-REGISTRO-02")
        if fila.origen_destino == "declarado":
            db.subir_nivel(s, cuenta, "mail_declarado")
            cuenta.mail_declarado = fila.destino
            cuenta.mail_declarado_confirmado = fechas.ahora_texto()
        else:
            db.subir_nivel(s, cuenta, "mail_padron")
        s.add(cuenta)
        s.commit()
        nivel = cuenta.nivel_fiabilidad
    _login_ok(request, _intentos_registro)
    return {"ok": True, "nivel": nivel}


@app.post("/api/apariencia")
def api_apariencia(request: Request, tema: str = Form("")):
    """El afiliado elige su modelo de diseño (PLAN_TEMAS.md, D2). Se guarda en
    su CUENTA, así lo ve igual en cualquier aparato; vacío vuelve al que eligió
    su sindicato. Un modelo que no existe no se guarda."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    if not db.guardar_tema_persona(cuil, tema, "afiliado"):
        raise HTTPException(400, "Ese modelo no existe.")
    return {"ok": True, "tema": temas.tema_valido(tema) or ""}


@app.post("/admin/apariencia/tu-dia")
async def admin_apariencia_tu_dia(request: Request):
    """El Super Admin elige qué rubros rotan en «Tu día», cada cuánto y si
    las efemérides incluyen las fechas con carga política. Lo que no está en
    el catálogo no se guarda (`tu_dia.normalizar_config`)."""
    sid = exigir_sindicato(request)
    _exigir_super_admin(request)
    _exigir_modulo(sid, "tu_dia")
    form = await request.form()
    db.set_tu_dia(sid, {"rubros": form.getlist("rubros"), "politicas": form.get("politicas") == "1",
                        "intervalo": form.get("intervalo", "")})
    return RedirectResponse("/admin?ok=tudia#apariencia", status_code=303)


def _super_admin_del_sindicato(request: Request) -> int:
    """Puerta común de las rutas de fotos propias: sesión de sindicato y Super
    Admin. Devuelve el sindicato de la sesión; el sindicato NUNCA viene del
    formulario ni de la url."""
    sid = exigir_sindicato(request)
    _exigir_super_admin(request)
    return sid


def _quien_sindicato(request: Request) -> str:
    ses = sesion_actual(request, "sindicato") or {}
    return f"sindicato:{ses.get('uid', 0)}"


@app.get("/admin/apariencia/fotos")
def admin_apariencia_fotos(request: Request, tema: str = Query(temas.TEMA_DEFECTO)):
    """Las fotos PROPIAS del sindicato para un modelo, sin los bytes (mismo
    contrato que `/plataforma/fotos-tema`)."""
    sid = _super_admin_del_sindicato(request)
    if temas.tema_valido(tema) is None:
        raise HTTPException(400, "Ese modelo no existe.")
    return {"tema": tema, "fotos": db.fotos_de_tema(tema, sid)}


@app.post("/admin/apariencia/fotos")
async def admin_apariencia_fotos_subir(request: Request, tema: str = Form(...),
                                       archivo: UploadFile = File(...), descripcion: str = Form(""),
                                       foco_x: float = Form(0.5), foco_y: float = Form(0.5)):
    """El Super Admin sube una foto propia de portada para un modelo (2026-11-06):
    se normaliza igual que las de plataforma (gris + original en color, mismos
    topes: `fotos_tema`) y queda disponible para ESTE sindicato desde ya."""
    sid = _super_admin_del_sindicato(request)
    if temas.tema_valido(tema) is None:
        raise HTTPException(400, "Ese modelo no existe.")
    normalizada = await _normalizar_foto_subida(archivo)
    fid = db.crear_foto_tema(temas.tema_valido(tema), normalizada, descripcion,
                             _quien_sindicato(request), foco_x, foco_y, sindicato_id=sid)
    return {"ok": True, "id": fid, "ancho": normalizada["ancho"], "alto": normalizada["alto"]}


@app.post("/admin/apariencia/fotos/{foto_id}")
def admin_apariencia_fotos_editar(request: Request, foto_id: int, descripcion: str = Form(None),
                                  foco_x: float = Form(None), foco_y: float = Form(None)):
    """Descripción (texto alternativo) y punto de interés de una foto propia.
    Una foto de otro sindicato o de la biblioteca global es un 404."""
    sid = _super_admin_del_sindicato(request)
    campos = {k: v for k, v in {"descripcion": descripcion, "foco_x": foco_x, "foco_y": foco_y}.items()
              if v is not None}
    if not db.editar_foto_tema(foto_id, sindicato_id=sid, **campos):
        raise HTTPException(404, "Sin foto")
    return {"ok": True}


@app.post("/admin/apariencia/fotos/{foto_id}/archivo")
async def admin_apariencia_fotos_reemplazar(request: Request, foto_id: int,
                                            archivo: UploadFile = File(...)):
    """Vuelve a subir el archivo de una foto propia: se normaliza igual que una
    nueva; el id, el foco y la descripción quedan como estaban."""
    sid = _super_admin_del_sindicato(request)
    normalizada = await _normalizar_foto_subida(archivo)
    if not db.reemplazar_archivo_foto_tema(foto_id, normalizada, sindicato_id=sid):
        raise HTTPException(404, "Sin foto")
    return {"ok": True, "id": foto_id, "ancho": normalizada["ancho"], "alto": normalizada["alto"]}


@app.post("/admin/apariencia/fotos/{foto_id}/borrar")
def admin_apariencia_fotos_borrar(request: Request, foto_id: int):
    """Borra una foto propia y la saca de la portada si estaba elegida (el
    modelo vuelve a la automática)."""
    sid = _super_admin_del_sindicato(request)
    if not db.borrar_foto_tema(foto_id, sindicato_id=sid):
        raise HTTPException(404, "Sin foto")
    return {"ok": True}


@app.post("/admin/apariencia/mia")
def admin_apariencia_mia(request: Request, tema: str = Form("")):
    """El operador del panel elige su modelo de diseño, para todos los
    sindicatos donde trabaja: vive en su CuentaPanel (una por persona)."""
    exigir_sindicato(request)
    ses = sesion_actual(request, "sindicato")
    with db.get_session() as s:
        usuario = s.get(UsuarioSindicato, ses.get("uid", 0))
        cuil = usuario.cuil if usuario else ""
    if not cuil or not db.guardar_tema_persona(cuil, tema, "panel"):
        raise HTTPException(400, "Ese modelo no existe.")
    return {"ok": True, "tema": temas.tema_valido(tema) or ""}


def _apariencia_del_sindicato(sid: int, sind, marca: dict) -> dict:
    """Lo que dibuja la pestaña Apariencia: los defaults del sindicato, la
    paleta, la prueba de lectura de sus cuatro colores y, por modelo, las
    fotos que puede usar con la elegida marcada (None = automática). Una
    elección que ya no está disponible (la foto se despublicó) se muestra
    como automática, que es lo que el afiliado ve en ese caso."""
    portadas = dict(sind.fotos_portada or {})
    modelos = []
    for clave, t in temas.TEMAS.items():
        fotos = db.fotos_disponibles(sid, clave)
        elegida = portadas.get(clave)
        modelos.append({"clave": clave, "nombre": t["nombre"], "descripcion": t["descripcion"],
                        "fotos": fotos,
                        "elegida": elegida if elegida in {f["id"] for f in fotos} else None,
                        # Cuánto color muestra la foto de este modelo (2026-10-29).
                        "saturacion": db.saturacion_foto_de(sid, clave),
                        "saturacion_publicaciones": db.saturacion_publicaciones_de(sid, clave),
                        # La automática (la más nueva) ¿tiene versión en color?
                        "auto_color": bool(fotos and fotos[0]["color"])})
    colores = [marca.get("color_base"), marca.get("color_primario"),
               marca.get("color_acento"), marca.get("color_secundario")]
    return {
        "tema_afiliados": temas.resolver_tema(None, sind.tema_afiliados),
        "tema_panel": temas.resolver_tema(None, sind.tema_panel),
        "paleta": temas.resolver_paleta(sind.paleta_tema),
        "paletas": temas.PALETAS,
        "modelos": modelos,
        "saturaciones": fotos_tema.SATURACIONES,
        "colores": colores,
        "prueba": temas.prueba_de_lectura(*colores),
        # «Tu día» se muestra SIEMPRE, con su estado: un módulo apagado que no
        # aparece no se puede adivinar (SDN, 2026-10-24).
        "tu_dia": {"config": tu_dia.config_efectiva(sind.tu_dia), "rubros": tu_dia.RUBROS,
                   "intervalos": tu_dia.INTERVALOS,
                   "habilitado": "tu_dia" in (sind.modulos_habilitados or [])},
    }


def _foto_de_formulario(valor):
    """El valor de un grupo "Foto de portada": None = no vino (no se toca),
    "auto" = la más nueva, un id = esa foto. Lo que no es ninguna de las
    tres vuelve como False y el formulario se rechaza."""
    if valor is None:
        return None
    v = valor.strip().lower()
    if v in ("", "auto"):
        return "auto"
    return int(v) if v.isdigit() else False


@app.post("/admin/apariencia")
def admin_apariencia(request: Request, tema_afiliados: str = Form(""), tema_panel: str = Form(""),
                     paleta: str = Form(""), foto_laguna: str = Form(None),
                     foto_noticiero: str = Form(None), saturacion_laguna: str = Form(None),
                     saturacion_noticiero: str = Form(None), publicaciones_laguna: str = Form(None),
                     publicaciones_noticiero: str = Form(None)):
    """El Super Admin elige la apariencia del sindicato (PLAN_TEMAS.md, D3 y
    D5): el modelo por defecto de los afiliados y de los operadores, la
    paleta, la foto de portada de cada modelo y cuánto color muestra
    (`fotos_tema.SATURACIONES`, 2026-10-29). Se valida TODO antes de
    guardar nada: un valor fuera del catálogo o una foto que este sindicato
    no puede usar rechazan el formulario entero, sin cambios a medias."""
    sid = exigir_sindicato(request)
    _exigir_super_admin(request)
    if not (temas.tema_valido(tema_afiliados) and temas.tema_valido(tema_panel)
            and temas.paleta_valida(paleta)):
        return RedirectResponse("/admin?err=apariencia#apariencia", status_code=303)
    saturaciones, publicaciones = {}, {}
    for destino, pares in ((saturaciones, (("laguna", saturacion_laguna), ("noticiero", saturacion_noticiero))),
                           (publicaciones, (("laguna", publicaciones_laguna), ("noticiero", publicaciones_noticiero)))):
        for tema, valor in pares:
            if valor is None:
                continue
            if fotos_tema.saturacion_valida(valor) is None:
                return RedirectResponse("/admin?err=apariencia#apariencia", status_code=303)
            destino[tema] = fotos_tema.saturacion_valida(valor)
    fotos = {}
    for tema, valor in (("laguna", foto_laguna), ("noticiero", foto_noticiero)):
        elegida = _foto_de_formulario(valor)
        if elegida is None:
            continue
        if elegida is False or (elegida != "auto" and elegida not in
                                {f["id"] for f in db.fotos_disponibles(sid, tema)}):
            return RedirectResponse("/admin?err=aparienciafoto#apariencia", status_code=303)
        fotos[tema] = None if elegida == "auto" else elegida
    if not db.set_apariencia_sindicato(sid, tema_afiliados, tema_panel, paleta):
        return RedirectResponse("/admin?err=apariencia#apariencia", status_code=303)
    for tema, foto_id in fotos.items():
        db.elegir_foto_portada(sid, tema, foto_id)
    for tema, nivel in saturaciones.items():
        db.elegir_saturacion_foto(sid, tema, nivel)
    for tema, nivel in publicaciones.items():
        db.elegir_saturacion_publicaciones(sid, tema, nivel)
    return RedirectResponse("/admin?ok=apariencia#apariencia", status_code=303)


@app.post("/api/perfil")
async def api_actualizar_perfil(request: Request, nombre: str = Form(""),
                                 apellidos: str = Form(""), nombres: str = Form(""),
                                 calle: str = Form(""),
                                 numero: str = Form(""), piso_depto: str = Form(""),
                                 localidad: str = Form(""), provincia: str = Form(""),
                                 codigo_postal: str = Form(""), latitud: str = Form(""),
                                 longitud: str = Form(""), precision_geo: str = Form(""),
                                 telefono: str = Form(""), mail: str = Form(""),
                                 fecha_nacimiento: str = Form(""),
                                 lab_calle: str = Form(""), lab_numero: str = Form(""),
                                 lab_piso_depto: str = Form(""), lab_localidad: str = Form(""),
                                 lab_provincia: str = Form(""), lab_codigo_postal: str = Form("")):
    """El trabajador edita su propio perfil -- todo menos el CUIL.

    **Domicilio laboral** (`lab_*`, opcional): es del EMPADRONAMIENTO en el
    sindicato activo, no de la persona (un gremio puede conocer un lugar de
    trabajo y otro no). Todo vacío = sin domicilio laboral; con algún campo
    cargado, provincia y localidad son obligatorias (400). Como el resto del
    perfil, un campo vacío borra. Sin mapa ni coordenadas.

    `fecha_nacimiento` (PLAN_LISTAS_VALIDACIONES.md, D4) es un dato más de
    la persona: opcional, en blanco borra como el resto, y una fecha que no
    se entiende es un 400 y no un texto guardado.

    Escribe en la PERSONA (`CuentaTrabajador`), así que el cambio se ve en
    TODOS los sindicatos donde esté empadronada. Hasta el 2026-09-22 escribía
    solo el empadronamiento del sindicato activo mientras el registro escribía
    todos, y la misma persona editando en dos pantallas dejaba dos domicilios
    distintos. Sigue exigiendo estar empadronado en el sindicato activo: el
    perfil se abre desde la app de un gremio.

    El domicilio pasa por el mismo `geo.campos_para_guardar` que usa el admin:
    lo que carga el afiliado y lo que carga el sindicato tienen que quedar
    idénticos, o el mismo domicilio se vería distinto según quién lo tocó
    último.

    **Acá un campo vacío SÍ borra**, al revés que en el registro: la persona
    está viendo lo que tiene cargado, así que dejar el teléfono en blanco es
    una decisión y no un "no lo completé".

    **Provincia y localidad son obligatorias** (geo.OBLIGATORIOS_AFILIADO).
    Es el único dato del domicilio que el sindicato realmente necesita para
    trabajar, y este formulario es la vía por la que se completa el padrón de
    la gente que ya estaba registrada antes de que se exigiera en el alta. El
    resto del domicilio y el globo en el mapa siguen siendo opcionales."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    if not ((apellidos.strip() and nombres.strip()) or nombre.strip()):
        raise HTTPException(400, "Completá tus apellidos y tus nombres.")
    faltan = geo.faltan_campos({"provincia": provincia, "localidad": localidad})
    if faltan:
        # Los dos campos son femeninos, así que "la" sirve para los dos; lo que
        # cambia es el número. Un "Falta localidad: las necesita" se lee como
        # un error del sistema y no como algo que la persona tiene que corregir.
        cuantos = len(faltan)
        raise HTTPException(400, ("Faltan " if cuantos > 1 else "Falta ")
                            + " y ".join("la " + campo for campo in faltan)
                            + (": tu sindicato las necesita" if cuantos > 1
                               else ": tu sindicato la necesita")
                            + " para agruparte por zona.")
    laboral = {"lab_calle": lab_calle, "lab_numero": lab_numero,
               "lab_piso_depto": lab_piso_depto, "lab_localidad": lab_localidad,
               "lab_provincia": lab_provincia, "lab_codigo_postal": lab_codigo_postal}
    faltan_lab = geo.faltan_domicilio_laboral(laboral)
    if faltan_lab:
        cuantos = len(faltan_lab)
        raise HTTPException(400, "Al domicilio laboral le falta "
                            + " y ".join("la " + campo for campo in faltan_lab) + "."
                            if cuantos == 1 else
                            "Al domicilio laboral le faltan "
                            + " y ".join("la " + campo for campo in faltan_lab) + ".")
    f_nacimiento = _fecha_formulario(fecha_nacimiento)
    if f_nacimiento is None:
        raise HTTPException(400, "La fecha de nacimiento no se entiende: usá el formato AAAA-MM-DD.")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    domicilio = geo.campos_para_guardar(
        {"calle": calle, "numero": numero, "piso_depto": piso_depto,
         "localidad": localidad, "provincia": provincia, "codigo_postal": codigo_postal},
        precision_geo, latitud, longitud)
    if not db.actualizar_perfil_trabajador(cuil, sid, nombre, domicilio, telefono, mail,
                                           fecha_nacimiento=f_nacimiento, laboral=laboral,
                                           apellidos=apellidos, nombres=nombres):
        raise HTTPException(404, "No se encontró tu empadronamiento en este sindicato.")
    nombre_guardado = db.nombre_trabajador(cuil, sid)
    persona = db.perfil_trabajador(cuil, sid) or {}
    return {"ok": True, "nombre": nombre_guardado,
            "primer_nombre": nombre_persona.primer_nombre(nombre_guardado) or "Trabajador",
            "apellidos": persona.get("apellidos", ""), "nombres": persona.get("nombres", "")}


@app.post("/api/geocodificar")
def api_geocodificar(request: Request, cuerpo: dict = Body(default={})):
    """Geocodificación para el afiliado que edita su propio domicilio.

    Ruta aparte de la del admin y no compartida, mismo criterio que
    Notificaciones y Trámites: los sistemas de los dos actores se separan
    aunque el cuerpo sea el mismo. Acá importa además porque este endpoint
    queda expuesto a TODO el padrón y no a un puñado de administradores --
    de ahí el tope por CUIL y por hora de `geo.permitir_a`.
    """
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    return _geocodificar(cuil, cuerpo.get("provincia", ""), cuerpo.get("localidad", ""),
                         cuerpo.get("calle", ""), cuerpo.get("numero", ""))


@app.get("/api/localidades")
def api_localidades(request: Request, provincia: str = "", q: str = ""):
    """Sugerencias de localidad para el afiliado (Georef, en vivo)."""
    if not sesion_actual(request, "trabajador"):
        raise HTTPException(403, "No autorizado")
    return {"localidades": geo.sugerir_localidades(provincia, q)}


@app.get("/api/seccionales")
def api_seccionales(request: Request):
    """Las seccionales GEORREFERENCIADAS del sindicato activo del afiliado.

    Es lo que consume "Seccionales cerca de mí". Devuelve solo datos de la
    institución -- nombre, dirección, contacto, horario, coordenadas --: ni
    un dato de otra persona. La distancia la calcula el navegador, porque
    **la ubicación del teléfono no viaja al servidor**: se pide con permiso,
    se usa en la pantalla y se descarta.
    """
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(403, "No autorizado")
    return {"seccionales": db.seccionales_ubicadas(sid),
            "mi_seccional_id": db.seccional_de_trabajador(cuil, sid)}


MAX_FOTO_PERFIL = imagenes.TOPE_ENTRADA  # el cliente ya la achica, pero el servidor no confía: una foto de celular sin achicar también entra y la achica `imagenes`
MIMES_FOTO_PERFIL = {"image/jpeg", "image/png", "image/webp"}


@app.post("/api/perfil/foto")
async def api_subir_foto_perfil(request: Request, foto: UploadFile = File(...)):
    """Foto de perfil, una por CUIL (no por sindicato). El achicado a muy
    baja resolución lo hace el cliente (canvas -> JPEG chico) antes de subir
    -- acá solo se valida tipo/tamaño, no se reprocesa la imagen de nuevo."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(403, "No autorizado")
    if (foto.content_type or "") not in MIMES_FOTO_PERFIL:
        raise HTTPException(400, "La foto tiene que ser JPEG, PNG o WEBP.")
    datos = await foto.read()
    if not datos:
        raise HTTPException(400, "Foto vacía.")
    r = _achicar_o_error(datos, "perfil", foto.filename or "")
    datos = r["datos"]
    if not db.guardar_foto_trabajador(cuil, datos, r["mime"]):
        raise HTTPException(404, "No se encontró tu cuenta.")
    return {"ok": True}


@app.get("/perfil-foto/{cuil}")
def servir_foto_perfil(cuil: str, request: Request):
    """La ve el propio trabajador dueño, o el admin de un sindicato donde
    ese CUIL esté empadronado (para el avatar en el chat de Trámites) --
    no es pública como el logo del sindicato."""
    ses_trab = sesion_actual(request, "trabajador")
    if ses_trab and _cuil_seguro(request) == cuil:
        pass
    else:
        ses_sind = sesion_actual(request, "sindicato")
        with db.get_session() as s:
            propio = ses_sind and s.exec(select(Trabajador).where(
                Trabajador.cuil == cuil, Trabajador.sindicato_id == ses_sind.get("sid"))).first()
        if not propio:
            raise HTTPException(403, "No autorizado")
    foto = db.foto_trabajador(cuil)
    if not foto:
        raise HTTPException(404, "Sin foto")
    return BinResponse(content=foto["datos"], media_type=foto["mime"],
                        headers={"Cache-Control": "no-cache"})


@app.get("/app/elegir/{sindicato_id}")
def app_elegir(sindicato_id: int, request: Request):
    resp = RedirectResponse("/app/inicio", status_code=303)
    set_cookie_segura(resp, "sind_elegido", str(sindicato_id))
    return resp


@app.get("/app/cambiar")
def app_cambiar():
    """Volver al selector de sindicato."""
    resp = RedirectResponse("/app/inicio", status_code=303)
    resp.delete_cookie("sind_elegido")
    return resp


def _qr_credencial(request: Request, cuil: str, sindicato_id: int, codigo_cred: str):
    """(svg, segundos_de_vida) del QR efímero de una credencial ya emitida.

    Un solo lugar arma la URL para que la primera pintada del servidor y las
    renovaciones de /api/credencial/qr no puedan divergir."""
    token = db.token_credencial(cuil, sindicato_id)
    codigo, vence_en = codigo_efimero(token)
    url = url_verificacion(str(request.base_url), token,
                            db.nombre_trabajador(cuil, sindicato_id), cuil,
                            codigo_cred, codigo)
    return qr_svg(url), vence_en


@app.get("/api/credencial/qr")
def api_qr_credencial(request: Request):
    """Emite un QR nuevo para la credencial del trabajador logueado.

    La app lo pide al abrir la pestaña Credencial y antes de cada vencimiento,
    así el código que se ve en pantalla siempre está vigente y una captura
    vieja no verifica."""
    ses = sesion_actual(request, "trabajador")
    cuil = _cuil_seguro(request)
    if not ses or not cuil:
        raise HTTPException(401, "Sesión vencida")
    sid = sindicato_activo_trabajador(request)
    if not sid:
        raise HTTPException(404, "Sin sindicato activo")
    codigo_cred = (db.credencial_de(cuil, sid) or {}).get("codigo")
    if not codigo_cred:
        raise HTTPException(404, "La credencial todavía no está emitida")
    svg, vence_en = _qr_credencial(request, cuil, sid, codigo_cred)
    return {"svg": svg, "vence_en": vence_en}


@app.get("/v/{token}", response_class=HTMLResponse)
def verificar_credencial(token: str, request: Request, k: str = ""):
    """Página pública de verificación de una credencial (detrás del QR). No
    requiere login: es lo que ve quien escanea. A propósito NO muestra el DNI.

    `k` es el código efímero que emitió la app al mostrar el QR. Sin un código
    válido y vigente no se muestra NINGÚN dato: es lo que hace que la captura
    de pantalla de un QR ajeno no sirva para hacerse pasar por el afiliado."""
    if not verificar_codigo_efimero(token, k):
        return templates.TemplateResponse("verificar_credencial.html", {
            "request": request, "datos": None, "marca": None,
            "motivo": "vencido", "minutos": TTL_QR_SEGUNDOS // 60,
        })
    datos = db.credencial_por_token(token)
    if datos:
        datos["vigencia_credencial"] = _fmt_fecha_ar(datos.get("vigencia_credencial"))
    return templates.TemplateResponse("verificar_credencial.html", {
        "request": request, "datos": datos, "motivo": "",
        "marca": db.marca_sindicato(datos["sindicato_id"]) if datos else None,
    })


# ---------- Recuperación de clave y cambio de la clave temporal (PLAN_REGISTRO.md, D6) ----------
# El afiliado y la empresa comparten la mecánica y no las tablas: cada rol tiene
# sus rutas, su cuenta y su tipo de código (aislamiento total trabajador/
# empleador), y lo común vive en estas funciones que reciben el rol.
CLAVE_MINIMA = 6
MENSAJE_RECUPERACION_SINDICATO = (
    "Si tu cuenta tiene un mail cargado por el sindicato, te mandamos un código. "
    "Si no te llega, pedile al sindicato que te restablezca la clave.")

# rol -> cómo se llama su cuenta, su identificador y cómo se ve su mail del padrón.
_ROLES_CLAVE = {
    "trabajador": {"tipo": "trabajador", "cuenta": CuentaTrabajador, "campo": "cuil",
                   "mail_padron": db.mail_padron_de, "login": "/ingresar",
                   "base": "/ingresar", "etiqueta": "CUIL", "abrir": lambda ident, cid: _abrir_sesion_trabajador(ident, cid)},
    "empleador": {"tipo": "empleador", "cuenta": CuentaEmpleador, "campo": "cuit",
                  "mail_padron": db.mail_padron_de_empresa, "login": "/ingresar-empresa",
                  "base": "/ingresar-empresa", "etiqueta": "CUIT", "abrir": lambda ident, cid: _abrir_sesion_empleador(ident, cid)},
}


def _fila_de_codigo_valida(s, d: dict, rol: str, proposito: str):
    """La fila del código que nombra un token firmado, SI es de esta persona,
    de este rol y de este propósito. El token ya viene firmado, pero un código
    de otro CUIL o de otro trámite no tiene que servir ni por error."""
    cfg = _ROLES_CLAVE[rol]
    fila = s.get(db.CodigoVerificacion, d.get("codigo_id") or 0)
    if (not fila or fila.tipo != cfg["tipo"] or fila.proposito != proposito
            or fila.identificador != d.get(cfg["campo"])):
        return None
    return fila


def _validar_claves_nuevas(clave: str, clave2: str):
    if clave != clave2:
        raise HTTPException(400, "Las dos claves no coinciden.")
    if len(clave) < CLAVE_MINIMA:
        raise HTTPException(400, f"La clave tiene que tener al menos {CLAVE_MINIMA} caracteres.")


def _pagina_recuperar(request: Request, rol: str):
    cfg = _ROLES_CLAVE[rol]
    return templates.TemplateResponse("recuperar_clave.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "rol": rol, "etiqueta": cfg["etiqueta"], "base": cfg["base"], "login": cfg["login"],
        "campo": cfg["campo"], "clave_minima": CLAVE_MINIMA})


def _recuperar_iniciar(request: Request, rol: str, identificador: str, token_captcha: str):
    """Paso 1: freno -> captcha -> busca la cuenta TAL CUAL (es una referencia,
    no un alta: sin verificador). Solo si hay cuenta con clave, mail del PADRÓN
    y canal de mail prendido se manda el código; en cualquier otro caso la
    respuesta es la misma, palabra por palabra, para no revelar si el número
    tiene cuenta. Un mail solo declarado no alcanza: la recuperación sin el
    mail del sindicato la hace el administrador."""
    cfg = _ROLES_CLAVE[rol]
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    if not captcha.verificar(token_captcha, _ip_de(request)):
        _login_fallo(request, _intentos_registro)
        raise ErrorApp("E-REGISTRO-01")
    ident = _norm_cuil(identificador)
    with db.get_session() as s:
        modelo = cfg["cuenta"]
        cuenta = s.exec(select(modelo).where(getattr(modelo, cfg["campo"]) == ident)).first()
        mail = ""
        if cuenta and cuenta.clave_hash and correo.habilitado():
            mail = cfg["mail_padron"](s, ident)
        if not mail:
            _login_fallo(request, _intentos_registro)
            return JSONResponse({"paso": "sindicato", "mensaje": MENSAJE_RECUPERACION_SINDICATO})
        fila, codigo = db.crear_codigo(s, cfg["tipo"], ident, "recuperacion", mail, "padron",
                                       _ip_de(request))
        s.commit()          # el pedido cuenta para el cupo aunque el mail no salga
        codigo_id = fila.id
    asunto, cuerpo = correo.texto_codigo_recuperacion(codigo, db.CODIGO_VIGENCIA_MINUTOS)
    if not correo.enviar(mail, asunto, cuerpo):
        raise ErrorApp("E-REGISTRO-06")
    _contar_pedido(request)            # también el que sale bien (QR-5)
    return JSONResponse({
        "paso": "codigo", "pista": correo.pista(mail),
        "token": auth.firmar_paso({cfg["campo"]: ident, "codigo_id": codigo_id},
                                  proposito="recuperacion")})


def _recuperar_confirmar(request: Request, rol: str, token: str, codigo: str,
                         clave: str, clave2: str):
    """Paso 3: el token del paso 1 + el código + la clave nueva dos veces. Las
    claves se validan ANTES de gastar el código, así un error de tipeo no
    obliga a pedir otro."""
    cfg = _ROLES_CLAVE[rol]
    if _login_bloqueado(request, _intentos_registro):
        raise ErrorApp("E-REGISTRO-05")
    d = auth.leer_paso(token, "recuperacion")
    if not d or not d.get(cfg["campo"]):
        raise ErrorApp("E-REGISTRO-02")
    _validar_claves_nuevas(clave, clave2)
    with db.get_session() as s:
        fila = _fila_de_codigo_valida(s, d, rol, "recuperacion")
        if not fila:
            raise ErrorApp("E-REGISTRO-02")
        resultado = db.verificar_codigo(s, fila.id, codigo)
        s.commit()          # también tras "incorrecto": el intento tiene que contar
        if resultado != "ok":
            _login_fallo(request, _intentos_registro)
            raise ErrorApp("E-REGISTRO-02")
        modelo = cfg["cuenta"]
        cuenta = s.exec(select(modelo).where(getattr(modelo, cfg["campo"]) == d[cfg["campo"]])).first()
        if not cuenta:
            raise ErrorApp("E-REGISTRO-02")
        cuenta.clave_hash = auth.hashear_clave(clave)
        cuenta.clave_temporal = False
        s.add(cuenta)
        s.commit()
    _login_ok(request, _intentos_registro)
    return RedirectResponse(f"{cfg['login']}?ok=clave", status_code=303)


def _pagina_cambiar_clave(request: Request, rol: str, token: str, error: str = "", status: int = 200):
    cfg = _ROLES_CLAVE[rol]
    d = auth.leer_paso(token, "cambio_clave")
    vigente = bool(d and d.get(cfg["campo"]))
    return templates.TemplateResponse("cambiar_clave.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "rol": rol, "etiqueta": cfg["etiqueta"], "base": cfg["base"], "login": cfg["login"],
        "token": token if vigente else "", "vencido": not vigente, "error": error,
        "clave_minima": CLAVE_MINIMA}, status_code=status)


def _cambiar_clave_temporal(request: Request, rol: str, token: str, clave_actual: str,
                            clave: str, clave2: str):
    """Reemplaza la clave temporal por la que elige la persona y RECIÉN ahí abre
    la sesión. Verificar la temporal acá (y no solo en el login) es lo que impide
    que el token firmado, por sí solo, alcance para elegir una clave. Los
    intentos con una temporal equivocada cuentan para el freno de los logins."""
    cfg = _ROLES_CLAVE[rol]
    if _login_bloqueado(request):
        return _pagina_cambiar_clave(request, rol, token,
                                     "Demasiados intentos seguidos. Esperá un minuto y volvé a intentar.", 429)
    d = auth.leer_paso(token, "cambio_clave")
    if not d or not d.get(cfg["campo"]):
        return _pagina_cambiar_clave(request, rol, "")
    if clave != clave2:
        return _pagina_cambiar_clave(request, rol, token, "Las dos claves no coinciden.", 400)
    if len(clave) < CLAVE_MINIMA:
        return _pagina_cambiar_clave(request, rol, token,
                                     f"La clave tiene que tener al menos {CLAVE_MINIMA} caracteres.", 400)
    if clave == clave_actual:
        return _pagina_cambiar_clave(request, rol, token,
                                     "Elegí una clave distinta de la temporal.", 400)
    with db.get_session() as s:
        modelo = cfg["cuenta"]
        cuenta = s.exec(select(modelo).where(getattr(modelo, cfg["campo"]) == d[cfg["campo"]])).first()
        if not cuenta or not cuenta.clave_temporal:
            return _pagina_cambiar_clave(request, rol, "")
        if not auth.verificar_clave(clave_actual, cuenta.clave_hash):
            _login_fallo(request)
            return _pagina_cambiar_clave(request, rol, token, "La clave temporal no es correcta.", 400)
        cuenta.clave_hash = auth.hashear_clave(clave)
        cuenta.clave_temporal = False
        s.add(cuenta)
        s.commit()
        cuenta_id = cuenta.id
    _login_ok(request)
    resp = cfg["abrir"](d[cfg["campo"]], cuenta_id)
    if resp is None:
        return RedirectResponse(f"{cfg['login']}?error=sinsind", status_code=303)
    return resp


@app.get("/ingresar/recuperar", response_class=HTMLResponse)
def recuperar_clave_pagina(request: Request):
    """Recuperar la clave del afiliado: CUIL + captcha, código al mail del
    padrón y clave nueva, los tres pasos en una página."""
    return _pagina_recuperar(request, "trabajador")


@app.post("/ingresar/recuperar/iniciar")
def recuperar_iniciar(request: Request, cuil: str = Form(""),
                      token_captcha: str = Form("", alias="cf-turnstile-response")):
    return _recuperar_iniciar(request, "trabajador", cuil, token_captcha)


@app.post("/ingresar/recuperar")
def recuperar_confirmar(request: Request, token: str = Form(""), codigo: str = Form(""),
                        clave: str = Form(""), clave2: str = Form("")):
    return _recuperar_confirmar(request, "trabajador", token, codigo, clave, clave2)


@app.get("/ingresar/cambiar-clave", response_class=HTMLResponse)
def cambiar_clave_pagina(request: Request, token: str = ""):
    """Cambio obligatorio de la clave temporal que puso el sindicato."""
    return _pagina_cambiar_clave(request, "trabajador", token)


@app.post("/ingresar/cambiar-clave")
def cambiar_clave_temporal(request: Request, token: str = Form(""), clave_actual: str = Form(""),
                           clave: str = Form(""), clave2: str = Form("")):
    return _cambiar_clave_temporal(request, "trabajador", token, clave_actual, clave, clave2)


@app.get("/trabajador/salir")
def trabajador_salir():
    resp = RedirectResponse("/ingresar", status_code=303)
    resp.delete_cookie(COOKIE_TRABAJADOR)
    resp.delete_cookie("cuil_trab")
    resp.delete_cookie("sind_elegido")
    return resp


# ================= Empleadores: sesión, login y app =================
# Mismo patrón que el trabajador (CuentaEmpleador/Empleador, cuit_emp/
# sind_elegido_emp en vez de cuil_trab/sind_elegido) -- ver Fase 3 del
# plan de Empleadores.

@app.get("/ingresar-empresa", response_class=HTMLResponse)
def ingresar_empresa(request: Request):
    """Pantalla de login/registro del empleador."""
    return templates.TemplateResponse("empresa_login.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "clave_minima": CLAVE_MINIMA, "google_activo": google_auth.configurado()})


def _abrir_sesion_empleador(cuit: str, cuenta_id: int):
    """Lo mismo que `_abrir_sesion_trabajador`, para la empresa."""
    sinds = db.sindicatos_de_cuit_empleador(cuit)
    if not sinds:
        return None
    token = auth.crear_sesion("empleador", id_usuario=cuenta_id, sindicato_id=0, ident=cuit)
    db.registrar_acceso("empresa", sindicato_id=sinds[0]["id"] if len(sinds) == 1 else None)
    resp = RedirectResponse("/empresa/inicio", status_code=303)
    set_cookie_segura(resp, COOKIE_EMPLEADOR, token)
    set_cookie_segura(resp, "cuit_emp", cuit)
    return resp


@app.post("/empresa/login")
def empresa_login(request: Request, cuit: str = Form(...), clave: str = Form(...)):
    if _login_bloqueado(request):
        return RedirectResponse("/ingresar-empresa?error=espera", status_code=303)
    cuit = _norm_cuil(cuit)
    with db.get_session() as s:
        cuenta = s.exec(select(CuentaEmpleador).where(CuentaEmpleador.cuit == cuit)).first()
        if not cuenta or not auth.verificar_clave(clave, cuenta.clave_hash):
            _login_fallo(request)
            return RedirectResponse("/ingresar-empresa?error=login", status_code=303)
        _rehash_si_hace_falta(s, cuenta, clave)
        cuenta_id = cuenta.id   # capturar el id ANTES de cerrar la sesión
        temporal = bool(cuenta.clave_temporal)
    _login_ok(request)
    if temporal:
        token = auth.firmar_paso({"cuit": cuit}, minutos=10, proposito="cambio_clave")
        return RedirectResponse(f"/ingresar-empresa/cambiar-clave?token={token}", status_code=303)
    resp = _abrir_sesion_empleador(cuit, cuenta_id)
    if resp is None:
        return RedirectResponse("/ingresar-empresa?error=sinsind", status_code=303)
    return resp


# ---- Ingreso con Google (google_auth.py) ----
# Google solo IDENTIFICA a quien YA tiene cuenta y cuyo mail (verificado por
# Google) figura en la ficha de UNA sola cuenta, en cualquiera de sus campos de
# mail; nunca crea cuentas ni reemplaza la clave (decisión de SDN, 2026-11-06).
# Todo es redirección del servidor (la CSP no deja cargar nada de Google):
# GET /ingresar/google -> Google -> GET /ingresar/google/callback -> la misma
# sesión que abre el login con clave. Una sola URL de retorno para los dos
# roles (el `state` firmado dice cuál), así en Google Cloud se registra una.
# Alcance: trabajador, empresa y panel del sindicato. El mail del operador es de
# su CUENTA (`CuentaPanel.mail`), como la clave: ver `db._cuentas_panel_con_mail`.
_PROPOSITO_GOOGLE = "google"
COOKIE_GOOGLE = "google_estado"
_GOOGLE_ROLES = {
    "trabajador": {"login": "/ingresar",
                   "abrir": lambda numero, cuenta_id: _abrir_sesion_trabajador(numero, cuenta_id)},
    "empleador": {"login": "/ingresar-empresa",
                  "abrir": lambda numero, cuenta_id: _abrir_sesion_empleador(numero, cuenta_id)},
    # El panel del sindicato: lo mismo que `POST /admin/login` DESPUÉS de la
    # clave -- un sindicato, sesión directa; varios, el selector. La clave
    # transitoria ya la frenó `db.cuenta_para_google` ("temporal").
    "panel": {"login": "/admin",
              "abrir": lambda cuil, cuenta_id: (
                  _seguir_al_panel(cuil, ops) if (ops := db.sindicatos_del_operador(cuil)) else None)},
}


def _google_redirect_uri(request: Request) -> str:
    """La URL de retorno EXACTA registrada en Google Cloud. En los entornos
    desplegados sale de `entorno.URLS` (no se confía en el Host del pedido:
    detrás del proxy de Render el esquema llega como http); en local, del
    pedido (http://localhost:8000)."""
    base = entorno.url_publica() or str(request.base_url)
    return base.rstrip("/") + "/ingresar/google/callback"


def _google_volver(rol: str, error: str, resp=None):
    """Vuelta al login del rol con un aviso; borra la cookie del intento."""
    destino = _GOOGLE_ROLES.get(rol, _GOOGLE_ROLES["trabajador"])["login"]
    resp = RedirectResponse(f"{destino}?error={error}", status_code=303)
    resp.delete_cookie(COOKIE_GOOGLE)
    return resp


def _google_iniciar(request: Request, rol: str):
    if not google_auth.configurado():
        raise HTTPException(404, "No encontrado")
    if _login_bloqueado(request):
        return _google_volver(rol, "espera")
    nonce = secrets.token_urlsafe(16)
    # El `state` va firmado y vence a los 10 minutos; el `nonce` viaja además en
    # una cookie del navegador que inició el intento, así un enlace de retorno
    # armado por un tercero (login CSRF) no abre sesión en otro navegador.
    state = auth.firmar_paso({"rol": rol, "n": nonce}, minutos=10, proposito=_PROPOSITO_GOOGLE)
    resp = RedirectResponse(
        google_auth.url_autorizacion(_google_redirect_uri(request), state, nonce), status_code=303)
    set_cookie_segura(resp, COOKIE_GOOGLE, nonce, max_age=600)
    return resp


@app.get("/ingresar/google")
def ingresar_google(request: Request):
    """Manda a Google a quien quiere ingresar como trabajador."""
    return _google_iniciar(request, "trabajador")


@app.get("/ingresar-empresa/google")
def ingresar_empresa_google(request: Request):
    """Lo mismo, para la empresa."""
    return _google_iniciar(request, "empleador")


@app.get("/admin/google")
def admin_google(request: Request):
    """Lo mismo, para el panel del sindicato. La vuelta es la misma
    `/ingresar/google/callback`: en Google Cloud no cambia ninguna URI."""
    return _google_iniciar(request, "panel")


@app.get("/ingresar/google/callback")
def ingresar_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    """Vuelta de Google. Valida el `state` y que el intento sea de este
    navegador, canjea el código, toma el mail verificado y abre la sesión del
    rol con las mismas funciones del login con clave. Todo lo que no cierra
    vuelve al login con un aviso; nunca se crea una cuenta."""
    if not google_auth.configurado():
        raise HTTPException(404, "No encontrado")
    datos = auth.leer_paso(state, _PROPOSITO_GOOGLE)
    rol = (datos or {}).get("rol", "")
    nonce = str((datos or {}).get("n", ""))
    cookie = request.cookies.get(COOKIE_GOOGLE, "")
    if (rol not in _GOOGLE_ROLES or not nonce
            or not secrets.compare_digest(cookie.encode(), nonce.encode())):
        return _google_volver("trabajador", "google")
    if _login_bloqueado(request):
        return _google_volver(rol, "espera")
    if error or not code:                      # canceló o Google rechazó
        return _google_volver(rol, "google")
    tokens = google_auth.canjear_codigo(code, _google_redirect_uri(request))
    identidad = google_auth.mail_verificado(tokens, nonce) if tokens else None
    if not identidad:
        _login_fallo(request)
        return _google_volver(rol, "google")
    mail, sub = identidad
    estado, cuenta_id, numero = db.cuenta_para_google(rol, mail, sub)
    if estado == "ninguna":
        return _google_volver(rol, "google_sinmail")
    if estado == "varias":
        return _google_volver(rol, "google_varias")
    if estado == "temporal":
        return _google_volver(rol, "google_temporal")
    db.entrar_con_google(rol, cuenta_id, sub, mail)
    resp = _GOOGLE_ROLES[rol]["abrir"](numero, cuenta_id)
    if resp is None:
        return _google_volver(rol, "sinsind")
    _login_ok(request)
    resp.delete_cookie(COOKIE_GOOGLE)
    return resp


@app.post("/empresa/registro/iniciar")
def empresa_registro_iniciar(request: Request, cuit: str = Form(""),
                             token_captcha: str = Form("", alias="cf-turnstile-response")):
    """Paso 1 del registro de la empresa: espejo de `/trabajador/registro/iniciar`
    con el CUIT, `CuentaEmpleador` y el mail de `Empleador`."""
    _registro_iniciar_previo(request, token_captcha)
    cuit = _norm_cuil(cuit)
    if _cuit_mal(cuit):
        _login_fallo(request, _intentos_registro)
        raise ErrorApp("E-IDENT-02")
    return _registro_iniciar(request, "empleador", cuit)


@app.post("/empresa/registro/mail")
def empresa_registro_mail(request: Request, token: str = Form(""), mail: str = Form("")):
    """Paso 2 del registro de la empresa: espejo de `/trabajador/registro/mail`."""
    return _registro_mail(request, "empleador", token, mail)


@app.post("/empresa/registro")
def empresa_registro(request: Request, cuit: str = Form(...), clave: str = Form(...),
                     token: str = Form(""), codigo: str = Form(""),
                     token_captcha: str = Form("", alias="cf-turnstile-response")):
    """Paso 3 del registro de la empresa (form clásico con redirect). Espejo
    de `trabajador_registro`: con el canal de mail prendido exige el token del
    paso 1 y el código; la cuenta nace con el nivel que acredita el origen y,
    si el mail fue declarado, queda en `mail_declarado` (el del padrón es del
    sindicato). Apagado y sin token, sigue como siempre y nace nivel 1."""
    # Freno y captcha antes de mirar el padrón: mismo criterio que el registro
    # del afiliado (PLAN_REGISTRO.md, etapa 1), con la misma tabla de IPs.
    if _login_bloqueado(request, _intentos_registro):
        return RedirectResponse("/ingresar-empresa?error=espera_registro", status_code=303)
    cuit = _norm_cuil(cuit)
    # Con un token válido del paso 1 PARA ESTE CUIT el captcha ya se resolvió
    # ahí (un token de Turnstile sirve una sola vez); sin él, es la única
    # puerta y se exige. Mismo criterio que el afiliado (QA-REG-01).
    if not _registro_token_ok(token, "empleador", cuit):
        if not captcha.verificar(token_captcha, _ip_de(request)):
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar-empresa?error=captcha", status_code=303)
        if correo.habilitado():
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar-empresa?error=paso", status_code=303)
    # Antes de buscarlo: un CUIT sin verificador válido no es de nadie. Vale
    # cualquier tipo (una empresa unipersonal tiene CUIT de persona).
    if _cuit_mal(cuit):
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar-empresa?error=cuit", status_code=303)
    if len(clave) < CLAVE_MINIMA:                       # antes de consumir el código (QA-REG-07)
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar-empresa?error=clave", status_code=303)
    # Validar que el CUIT esté dado de alta como Empleador activo en al menos un sindicato
    sinds = db.sindicatos_de_cuit_empleador(cuit)
    if not sinds:
        _login_fallo(request, _intentos_registro)
        return RedirectResponse("/ingresar-empresa?error=nohabilitado", status_code=303)
    with db.get_session() as s:
        existe = s.exec(select(CuentaEmpleador).where(CuentaEmpleador.cuit == cuit)).first()
        if existe and existe.clave_hash:
            _login_fallo(request, _intentos_registro)
            return RedirectResponse("/ingresar-empresa?error=yaexiste", status_code=303)
        origen, mail_declarado, error = _registro_confirmar(s, "empleador", cuit, token, codigo)
        if error:
            _login_fallo(request, _intentos_registro)
            return RedirectResponse(f"/ingresar-empresa?error={error}", status_code=303)
        cuenta = existe or CuentaEmpleador(cuit=cuit)
        cuenta.clave_hash = auth.hashear_clave(clave)
        if mail_declarado:
            cuenta.mail_declarado = mail_declarado
            cuenta.mail_declarado_confirmado = fechas.ahora_texto()
        s.add(cuenta)
        _registro_nivel(s, cuenta, origen)
        # marcar las altas de este CUIT como registradas
        for e in s.exec(select(Empleador).where(Empleador.cuit == cuit)).all():
            e.registrado = True
            s.add(e)
        s.commit()
    _login_ok(request, _intentos_registro)
    token_sesion = auth.crear_sesion("empleador", sindicato_id=0, ident=cuit)
    resp = RedirectResponse("/empresa/inicio", status_code=303)
    set_cookie_segura(resp, COOKIE_EMPLEADOR, token_sesion)
    set_cookie_segura(resp, "cuit_emp", cuit)
    return resp


@app.get("/empresa/inicio", response_class=HTMLResponse)
def empresa_inicio(request: Request):
    """Portada del empleador (mirror de admin_portada.html/portada.html):
    tarjetas para lo que tenga habilitado + círculo de perfil editable con
    foto. Sin capa de módulos propia -- Notificaciones y Trámites externos
    siempre están, gatean juntos con el módulo "empleadores" del sindicato
    (ya verificado para que exista la fila Empleador en primer lugar)."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        return RedirectResponse("/ingresar-empresa", status_code=303)

    sinds = db.sindicatos_de_cuit_empleador(cuit)
    elegido = request.cookies.get("sind_elegido_emp", "")
    sid_activo = None
    if len(sinds) == 1:
        sid_activo = sinds[0]["id"]
    elif elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                sid_activo = sd["id"]
    if not sid_activo:
        return templates.TemplateResponse("elegir_sindicato_empresa.html", {
            "request": request, "sindicatos": sinds, "marca_plataforma": db.marca_plataforma(),
        })

    marca = db.marca_sindicato(sid_activo)
    perfil = db.perfil_empleador(cuit, sid_activo)
    # El modelo de diseño (PLAN_TEMAS.md): el que eligió la empresa en su
    # perfil o, si no eligió, el que el sindicato eligió para sus afiliados.
    apariencia = db.apariencia_de(sid_activo, cuit, rol="empresa")
    # Una sola lectura de los mensajes: de ahí salen el globo, la línea de
    # estado del acceso y los últimos tres que se muestran en la portada.
    notificaciones = db.notificaciones_de_empleador(cuit, sid_activo)
    tramites = db.tramites_de_empresa(cuit, sid_activo)
    return templates.TemplateResponse("empresa_portada.html", {
        "request": request, "sindicato": marca["nombre"], "marca": marca,
        "apariencia": apariencia,
        "foto_portada": _url_foto_portada(sid_activo, apariencia["tema"]),
        "marca_plataforma": db.marca_plataforma(),
        "cuit": cuit, "razon_social": perfil["razon_social"] if perfil else "",
        "iniciales": _iniciales_sindicato(marca["nombre"]),
        "perfil": perfil, "provincias": db.PROVINCIAS_AR,
        "tiene_foto_perfil": bool(db.foto_empleador(cuit)),
        "notificaciones_no_leidas": sum(1 for n in notificaciones if not n["leida_en"]),
        "ultimas_notificaciones": [{**n, "fecha_hora": _fmt_fecha_hora_corta(n["enviado_en"])}
                                   for n in notificaciones[:3]],
        "tramites_novedades": sum(1 for t in tramites if t["novedad"]),
        "tramites_en_curso": sum(1 for t in tramites if t["estado"] != "terminado"),
    })


@app.get("/empresa", response_class=HTMLResponse)
def app_empresa(request: Request):
    """La app del empleador -- una sola pantalla con tabbar (Notificaciones/
    Trámites), sin una portada separada como tiene el trabajador (con solo
    2 funcionalidades no hace falta esa capa extra). Si el CUIT está en
    varios sindicatos y no eligió, muestra el selector."""
    ses = sesion_actual(request, "empleador")
    cuit = _cuit_seguro(request)
    if not ses or not cuit:
        return RedirectResponse("/ingresar-empresa", status_code=303)

    sinds = db.sindicatos_de_cuit_empleador(cuit)
    elegido = request.cookies.get("sind_elegido_emp", "")

    sid_activo = None
    if len(sinds) == 1:
        sid_activo = sinds[0]["id"]
    elif elegido:
        for sd in sinds:
            if str(sd["id"]) == elegido:
                sid_activo = sd["id"]

    if sid_activo:
        marca = db.marca_sindicato(sid_activo)
        with db.get_session() as s:
            empleador = s.exec(select(Empleador).where(
                Empleador.sindicato_id == sid_activo, Empleador.cuit == cuit)).first()
        # Afuera del `with`: apariencia_de abre su propia sesión, y un request
        # nunca tiene dos conexiones del pool tomadas a la vez.
        apariencia = db.apariencia_de(sid_activo, cuit, rol="empresa")
        return templates.TemplateResponse("empresa.html", {
            "request": request, "sindicato": marca["nombre"], "marca": marca,
            "apariencia": apariencia,
            "marca_plataforma": db.marca_plataforma(),
            "iniciales": _iniciales_sindicato(marca["nombre"]),
            "cuit": cuit, "razon_social": empleador.razon_social if empleador else "",
            "modulos": _modulos_de(sid_activo),
            "tiene_foto_perfil": bool(db.foto_empleador(cuit)),
        })
    # Varios y no eligió → selector
    return templates.TemplateResponse("elegir_sindicato_empresa.html", {
        "request": request, "sindicatos": sinds, "marca_plataforma": db.marca_plataforma(),
    })


@app.get("/empresa/elegir/{sindicato_id}")
def empresa_elegir(sindicato_id: int, request: Request):
    resp = RedirectResponse("/empresa/inicio", status_code=303)
    set_cookie_segura(resp, "sind_elegido_emp", str(sindicato_id))
    return resp


@app.get("/empresa/cambiar")
def empresa_cambiar():
    """Volver al selector de sindicato."""
    resp = RedirectResponse("/empresa/inicio", status_code=303)
    resp.delete_cookie("sind_elegido_emp")
    return resp


# ---------- Recuperación de clave y cambio de la clave temporal de la empresa ----------
# Espejo de las rutas del afiliado (ver `_ROLES_CLAVE`): CuentaEmpleador, CUIT y
# el mail del primer alta de Empleador que lo tenga.
@app.get("/ingresar-empresa/recuperar", response_class=HTMLResponse)
def empresa_recuperar_pagina(request: Request):
    return _pagina_recuperar(request, "empleador")


@app.post("/ingresar-empresa/recuperar/iniciar")
def empresa_recuperar_iniciar(request: Request, cuit: str = Form(""),
                              token_captcha: str = Form("", alias="cf-turnstile-response")):
    return _recuperar_iniciar(request, "empleador", cuit, token_captcha)


@app.post("/ingresar-empresa/recuperar")
def empresa_recuperar_confirmar(request: Request, token: str = Form(""), codigo: str = Form(""),
                                clave: str = Form(""), clave2: str = Form("")):
    return _recuperar_confirmar(request, "empleador", token, codigo, clave, clave2)


@app.get("/ingresar-empresa/cambiar-clave", response_class=HTMLResponse)
def empresa_cambiar_clave_pagina(request: Request, token: str = ""):
    return _pagina_cambiar_clave(request, "empleador", token)


@app.post("/ingresar-empresa/cambiar-clave")
def empresa_cambiar_clave_temporal(request: Request, token: str = Form(""), clave_actual: str = Form(""),
                                   clave: str = Form(""), clave2: str = Form("")):
    return _cambiar_clave_temporal(request, "empleador", token, clave_actual, clave, clave2)


@app.get("/empresa/salir")
def empresa_salir():
    resp = RedirectResponse("/ingresar-empresa", status_code=303)
    resp.delete_cookie(COOKIE_EMPLEADOR)
    resp.delete_cookie("cuit_emp")
    resp.delete_cookie("sind_elegido_emp")
    return resp


# ================= Entornos: landing interna y versión =================
# Pedido de Sd (2026-09-07): con Pruebas y Demo iguales a la vista es fácil
# entrar al login equivocado. /entornos junta los 8 accesos (4 logins x
# Pruebas/Demo), cada entorno con su color, y la versión que corre en cada
# uno. Detalle en HISTORIAL.md, "Landing de entornos".

ROLES_LOGIN = [
    {"clave": "trabajador", "nombre": "Trabajador", "ruta": "/ingresar"},
    {"clave": "admin", "nombre": "Sindicato", "ruta": "/admin"},
    {"clave": "empresa", "nombre": "Empresa", "ruta": "/ingresar-empresa"},
    {"clave": "plataforma", "nombre": "Plataforma", "ruta": "/plataforma"},
]


def _versiones():
    """Las tres apps con versión propia en version.py. Empresa no lleva
    una, y la landing lo dice en vez de inventarle un número."""
    return {"trabajador": VERSION_TRABAJADOR, "admin": VERSION_ADMIN,
            "plataforma": VERSION_PLATAFORMA, "fecha": FECHA_VERSION}


@app.get("/api/version")
def api_version():
    """Versión de cada app y entorno de ESTE servicio, en JSON. Público y
    con CORS abierto a propósito: la landing /entornos de Pruebas le
    pregunta a la demo (otro origen) qué versión corre, sin entrar a ningún
    "Acerca de". No cuenta nada que el distintivo o el "Acerca de" no
    muestren ya."""
    return JSONResponse({"entorno": entorno.ENTORNO, **_versiones()},
                        headers={"Access-Control-Allow-Origin": "*",
                                 "Cache-Control": "no-store"})


@app.get("/entornos", response_class=HTMLResponse)
def entornos(request: Request):
    """Landing interna de accesos. Existe SOLO donde se muestra el
    distintivo (local/pruebas, entorno.py): en la demo responde 404 aunque
    el código llegue promovido, porque es una herramienta del equipo y no
    algo para mostrarle a un sindicato. MUESTRA_DISTINTIVO se lee por
    request (no al importar) para que un test pueda simular la demo."""
    if not entorno.MUESTRA_DISTINTIVO:
        raise HTTPException(404, "No existe en este entorno")
    aviso = request.query_params.get("aviso", "")
    # Sin pase no se ve nada: ni accesos ni recursos. Solo la pantalla del
    # PIN (entorno.PIN_LANDING), que deja el pase de 30 días en la cookie.
    if not _pase_landing(request):
        return templates.TemplateResponse("entornos_pin.html", {
            "request": request, "marca_plataforma": db.marca_plataforma(), "aviso": aviso,
            # A dónde ir después del PIN: el recurso que se pidió por enlace
            # directo (_exigir_pase lo manda acá con ?siguiente=).
            "siguiente": _siguiente_seguro(request.query_params.get("siguiente", "")),
            "pin_habilitado": entorno.PIN_LANDING_HABILITADO,
        })
    # Prellenar solo las versiones de este mismo servicio (las de Pruebas
    # cuando se sirve desde Pruebas); las del otro entorno las trae el JS.
    versiones = {entorno.ENTORNO: _versiones()} if entorno.ENTORNO in entorno.URLS else {}
    return templates.TemplateResponse("entornos.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "urls": entorno.URLS, "roles": ROLES_LOGIN, "versiones": versiones,
        # Recursos (recursos.py): el catálogo completo y el aviso de la
        # última acción.
        "recursos": recursos.catalogo(), "aviso": aviso, "hoy": fechas.hoy().isoformat(),
        "tamanio_max_mb": recursos.TAMANIO_MAX // (1024 * 1024),
        # Tests: el detalle de servidor y la lista se piden también por JS
        # (polling), pero se prellenan acá para que la pestaña no arranque
        # vacía si alguien entra directo con #tests.
        "entorno_actual": entorno.ENTORNO,
        "tests_recientes": db.tests_carga_recientes(20) if entorno.ENTORNO == "pruebas" else [],
        # CPU/RAM: funciona en cualquier entorno que tenga sus propias
        # RENDER_API_KEY/RENDER_WEB_SERVICE_ID/RENDER_DB_ID -- hoy solo
        # Pruebas las tiene, así que en Demo queda "configurado": false
        # (render_admin.py lo maneja solo, sin romper la página).
        "render_estado": render_admin.estado_servidor(),
        "escalones_default_lecturas": ",".join(map(str, ESCALONES_DEFAULT_LECTURAS)),
        "escalones_default_recibos": ",".join(map(str, ESCALONES_DEFAULT_RECIBOS)),
    })


# ---- PIN de la landing ----
# Intentos fallidos por IP, en memoria del proceso: cinco seguidos y ese
# origen espera un minuto. No es un cerrojo serio (se reinicia con cada
# deploy y hay un solo proceso), pero vuelve inútil el tanteo a mano y le
# da sentido a un PIN de ocho dígitos. Detalle en HISTORIAL.md.
PIN_MAX_FALLOS = 5
PIN_ESPERA_SEGUNDOS = 60
_intentos_pin: dict[str, list] = {}     # ip -> [fallos, bloqueado_hasta]


def _ip_de(request: Request) -> str:
    """La IP del visitante: la que escribe el borde en CF-Connecting-IP; si no
    viene, X-Forwarded-For de Render; sin proxy, la del socket."""
    borde = request.headers.get("cf-connecting-ip", "").strip()
    if borde:
        return borde
    reenviada = request.headers.get("x-forwarded-for", "")
    if reenviada:
        return reenviada.split(",")[0].strip()
    return request.client.host if request.client else "?"


def _pin_bloqueado(ip: str) -> bool:
    import time
    estado = _intentos_pin.get(ip)
    return bool(estado) and estado[1] > time.time()


def _pin_fallo(ip: str) -> None:
    import time
    estado = _intentos_pin.setdefault(ip, [0, 0.0])
    estado[0] += 1
    if estado[0] >= PIN_MAX_FALLOS:
        estado[0] = 0
        estado[1] = time.time() + PIN_ESPERA_SEGUNDOS
    # Que la tabla no crezca sin límite si alguien tantea desde muchas IPs.
    if len(_intentos_pin) > 5000:
        _intentos_pin.clear()


@app.post("/entornos/pin")
def entornos_pin(request: Request, pin: str = Form(""), siguiente: str = Form("")):
    """El PIN de ocho dígitos, una vez por dispositivo: deja el pase de 30
    días (recursos.crear_pase) en una cookie Lax, así un POST desde otro
    sitio no la manda y el pase no sirve para subir o quitar desde afuera.
    `siguiente`: el recurso pedido por enlace directo antes del PIN; con el
    pase puesto se abre ese documento en vez de la landing, así un enlace
    a /recursos/.../archivo se puede compartir con solo el PIN."""
    _exigir_landing()
    if not entorno.PIN_LANDING_HABILITADO:
        # PIN retirado al cerrar R1: la landing entra con usuario nominal.
        return RedirectResponse("/entornos", status_code=303)
    ip = _ip_de(request)
    siguiente = _siguiente_seguro(siguiente)
    cola = f"&siguiente={quote(siguiente, safe='')}" if siguiente else ""
    if _pin_bloqueado(ip):
        return RedirectResponse(f"/entornos?aviso=espera{cola}", status_code=303)
    if not entorno.verificar_pin(pin):
        _pin_fallo(ip)
        return RedirectResponse(f"/entornos?aviso=pin{cola}", status_code=303)
    _intentos_pin.pop(ip, None)
    resp = RedirectResponse(siguiente or "/entornos", status_code=303)
    set_cookie_segura(resp, recursos.COOKIE_PASE, recursos.crear_pase(), max_age=recursos.PASE_SEGUNDOS)
    return resp


@app.get("/entornos/salir")
def entornos_salir():
    """Cierra la sesión de la landing: borra el pase del PIN (cookie de 30
    días) y la sesión de plataforma, así /entornos vuelve a pedir usuario y
    clave. Útil para cambiar de usuario o para probar el login nominal cuando
    quedó un pase viejo del PIN (SPRINT_R1.md)."""
    resp = RedirectResponse("/entornos", status_code=303)
    resp.delete_cookie(recursos.COOKIE_PASE, path="/")
    resp.delete_cookie(COOKIE_PLATAFORMA, path="/")
    return resp


@app.post("/entornos/login")
def entornos_login(request: Request, usuario: str = Form(...), clave: str = Form(...),
                   siguiente: str = Form("")):
    """Login de la landing por usuario nominal de plataforma (SPRINT_R1.md,
    H-0003): la misma credencial que /plataforma abre /entornos. Deja la
    sesión de plataforma, que `_pase_landing` ya reconoce. El PIN sigue como
    fallback hasta cerrar la transición (etapa 4). Un usuario con la cuenta
    sin completar va primero a /plataforma/completar."""
    _exigir_landing()
    siguiente = _siguiente_seguro(siguiente)
    cola = f"&siguiente={quote(siguiente, safe='')}" if siguiente else ""
    if _login_bloqueado(request):
        return RedirectResponse(f"/entornos?aviso=espera{cola}", status_code=303)
    res = _login_plataforma_nominal((usuario or "").strip(), clave, request)
    if res == "vencida":
        _login_fallo(request)
        return RedirectResponse(f"/entornos?aviso=vencida{cola}", status_code=303)
    if not res:
        _login_fallo(request)
        return RedirectResponse(f"/entornos?aviso=login{cola}", status_code=303)
    _login_ok(request)
    token, pendiente = res
    destino = "/plataforma/completar" if pendiente else (siguiente or "/entornos")
    resp = RedirectResponse(destino, status_code=303)
    set_cookie_segura(resp, COOKIE_PLATAFORMA, token)
    return resp


# ================= Tests: pestaña de test de estrés en /entornos =================
# Pedido de Sd (2026-09-09): correr el test de estrés (carga/, ver
# carga/README.md) desde un botón en vez de la terminal, y ver ahí mismo
# cómo está configurado el servidor. El botón NO corre el generador en este
# mismo proceso -- competiría por su propia CPU/red con el servidor que
# está midiendo y los números saldrían falsos -- sino que crea un Job de
# Render (contenedor aparte, mismo código y variables de entorno) que corre
# carga/correr_job.py. Ese Job y esta página no comparten proceso ni
# filesystem: se comunican solo a través de la tabla TestCarga (db.py).
# Mismo gate que el resto de /entornos (PIN o sesión de plataforma) -- sin
# login propio por ahora, a reforzar después (ver BACKLOG.md).
ESCALONES_DEFAULT_LECTURAS = [50, 100, 200, 400, 800]
ESCALONES_DEFAULT_RECIBOS = [2, 5, 10, 20]
# El informe completo (gráfico, glosario, diagnóstico) se sirve DESDE ACÁ
# mismo (/entornos/informe, templates/informe_completo.html) -- pedido
# explícito de Sd (2026-09-10): "lo quiero todo en el sitio". Antes vivía
# como Artifact externo de claude.ai, pero ese link exigía iniciar sesión
# (vía GitHub) para verlo -- el mismo problema que ya se había resuelto
# una vez sacando los links directos a GitHub. Ruta relativa: funciona
# igual en Pruebas y Demo, sin hardcodear el dominio.
URL_INFORME_COMPLETO = "/entornos/informe"


def _parsear_escalones(texto: str, default: list) -> list:
    try:
        vals = [int(x.strip()) for x in texto.split(",") if x.strip()]
        vals = [v for v in vals if 0 < v <= 1000]
        return vals or default
    except ValueError:
        return default


@app.post("/entornos/tests/correr")
def entornos_tests_correr(request: Request, tipo: str = Form("lecturas"),
                          escalones: str = Form(""), duracion_seg: int = Form(120)):
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")
    if entorno.ENTORNO != "pruebas":
        raise HTTPException(400, "El test de carga solo corre en Pruebas.")
    if tipo not in ("lecturas", "recibos"):
        raise HTTPException(400, "Tipo de test inválido.")
    default = ESCALONES_DEFAULT_LECTURAS if tipo == "lecturas" else ESCALONES_DEFAULT_RECIBOS
    escalones_ok = _parsear_escalones(escalones, default)
    duracion_seg = max(30, min(duracion_seg, 600))  # entre 30s y 10 min por escalón, cordura
    # Snapshot de la config AL MOMENTO de lanzar (workers, plan, pool): sin
    # esto, la página de detalle de un test viejo mostraría la config de
    # HOY, no la que tenía cuando corrió -- justo lo que hace falta para
    # comparar corridas con distinta cantidad de workers.
    config_al_correr = render_admin.estado_servidor()
    test_id = db.crear_test_carga(tipo, {
        "escalones": escalones_ok, "duracion_seg": duracion_seg,
        "config": {k: config_al_correr.get(k) for k in
                   ("workers_uvicorn", "plan_web", "plan_db", "pool_size", "max_overflow")},
    })
    resultado = render_admin.crear_job(f"python carga/correr_job.py {test_id}")
    if "error" in resultado:
        db.actualizar_test_carga(test_id, estado="error", error_detalle=resultado["error"])
    else:
        db.fijar_job_test_carga(test_id, resultado.get("id", ""))
    return RedirectResponse("/entornos?aviso=test_lanzado#tests", status_code=303)


def _pin_de_script(pin: str) -> bool:
    """El PIN que mandan los scripts de carga en el header X-Pin-Entornos.
    Vale SOLO si el PIN de la landing está habilitado (PIN_ENTORNOS_HABILITADO,
    apagado desde el cierre de R1): antes estas dos rutas lo aceptaban aunque
    el ingreso con PIN estuviera apagado, y con el PIN por defecto, que está
    escrito en el repositorio, cualquiera publicaba o borraba la lista de
    Tests de Pruebas (XSK H-0023, 2026-11-04)."""
    return entorno.PIN_LANDING_HABILITADO and entorno.verificar_pin(pin)


@app.post("/entornos/tests/publicar")
def entornos_tests_publicar(request: Request, payload: dict = Body(...),
                             x_pin_entornos: str = Header(default="")):
    """Publica en la lista de Tests un test ya corrido AFUERA de la app
    (por ejemplo `carga/correr.sh` con k6, corrido a mano para un
    experimento de infraestructura) -- sin esto, esos resultados solo
    quedan en `carga/log/` y en el informe, y no aparecen en
    /entornos#tests-pruebas junto a los disparados con el botón. Pedido
    explícito de Sd (2026-09-10): "que terminado el test, todos sean
    publicados", sea cual sea la herramienta que lo corrió.
    Acepta el mismo pase de cookie que el resto de /entornos (para
    publicar a mano desde el navegador/curl con sesión) O el PIN en el
    header X-Pin-Entornos (para que `correr.sh` lo llame de punta a punta
    sin login interactivo)."""
    _exigir_landing()
    if not (_pase_landing(request) or _pin_de_script(x_pin_entornos)):
        raise HTTPException(403, "Iniciá sesión en la landing (o, con el PIN habilitado, mandalo en X-Pin-Entornos).")
    if entorno.ENTORNO != "pruebas":
        raise HTTPException(400, "El test de carga solo corre en Pruebas.")
    tipo = payload.get("tipo")
    if tipo not in ("lecturas", "recibos", "experimento", "exactitud"):
        raise HTTPException(400, "Tipo de test inválido.")
    resumen = payload.get("resumen") or []
    if not resumen:
        raise HTTPException(400, "Falta el resumen del test.")
    if tipo == "exactitud":
        # Una prueba de exactitud (PLAN_PRUEBAS_BANCARIA.md): recibos reales
        # leídos por la IA y validados por la app, uno por fila, contra lo
        # que se esperaba de cada uno. La arma carga/publicar_exactitud.py.
        if not all(isinstance(f, dict) and f.get("archivo") for f in resumen):
            raise HTTPException(400, "Una prueba de exactitud espera un recibo por fila, con 'archivo'.")
        parametros = {k: payload.get(k) for k in
                      ("nombre", "subtitulo", "objetivo", "config", "advertencias",
                       "veredicto", "veredicto_ok", "conclusion", "inicio_ba", "fin_ba",
                       "totales", "causas")}
    elif tipo == "experimento":
        # Un experimento completo: varias fases (lecturas, recibos, lectores
        # en paralelo), cada una con sus escalones y la carga medida de web
        # y de Postgres. Lo arma carga/consolidar.py desde los datos crudos.
        if not all(isinstance(f, dict) and "filas" in f for f in resumen):
            raise HTTPException(400, "Un experimento espera fases con 'filas'.")
        parametros = {k: payload.get(k) for k in
                      ("numero", "nombre", "subtitulo", "objetivo", "config",
                       "advertencias", "veredicto", "conclusion", "inicio_ba", "fin_ba")}
    else:
        parametros = {
            "escalones": payload.get("escalones") or [f.get("escalon") for f in resumen],
            "duracion_seg": payload.get("duracion_seg"),
            "config": payload.get("config") or {},
        }
    test_id = db.crear_test_carga(tipo, parametros)
    db.actualizar_test_carga(
        test_id, estado="listo", resumen=resumen,
        terminado_en=payload.get("terminado_en") or fechas.ahora_con_segundos())
    return {"id": test_id}


@app.post("/entornos/tests/borrar-todo")
def entornos_tests_borrar_todo(request: Request, x_pin_entornos: str = Header(default="")):
    """Vacía la lista de tests y reinicia la numeración en 1. Se usa para
    republicar la serie completa desde carga/experimentos.json cuando el
    contenido cambió de forma (ver db.borrar_todos_los_tests_carga)."""
    _exigir_landing()
    if not (_pase_landing(request) or _pin_de_script(x_pin_entornos)):
        raise HTTPException(403, "Iniciá sesión en la landing (o, con el PIN habilitado, mandalo en X-Pin-Entornos).")
    if entorno.ENTORNO != "pruebas":
        raise HTTPException(400, "Solo en Pruebas.")
    return {"borrados": db.borrar_todos_los_tests_carga()}


# ==================== Solapa "Planes": subir y bajar de plan ====================
# Cambiar de plan corta el servicio: el web se reinicia y la base queda un
# minuto devolviendo error. Por eso todo esto vive SOLO en Pruebas, igual que
# los tests -- en Demo la solapa aparece deshabilitada con el motivo a la
# vista, y estas rutas rechazan cualquier intento aunque alguien las llame a
# mano.


def _exigir_planes(request: Request):
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")
    if entorno.ENTORNO != "pruebas":
        raise HTTPException(
            400, "Los planes se administran solo desde Pruebas: cambiar de plan "
                 "reinicia el servicio y Demo la ven sindicatos e inversor.")


@app.get("/api/entornos/planes")
def api_entornos_planes(request: Request):
    """Lo que la solapa pide al abrirse y cada vez que se aplica algo: plan
    actual de cada servicio, si están activos, el catálogo con precios y las
    reglas programadas. Todo en una sola llamada para que la pantalla no
    muestre mitad vieja y mitad nueva."""
    _exigir_planes(request)
    return {
        "estado": render_admin.estado_planes(),
        "catalogo": render_planes.catalogo(),
        "programados": db.planes_programados(),
        "historial": db.cambios_de_plan(15),
    }


@app.post("/entornos/planes/aplicar")
def entornos_planes_aplicar(request: Request, payload: dict = Body(...)):
    """El botón "Aplicar ahora". `destino` es "web" o "db"."""
    _exigir_planes(request)
    destino = payload.get("destino")
    plan = (payload.get("plan") or "").strip()
    if destino not in ("web", "db"):
        raise HTTPException(400, "Destino inválido.")
    if not render_planes.buscar(destino, plan):
        raise HTTPException(400, f"El plan '{plan}' no está en el catálogo de Render.")

    estado = render_admin.estado_planes()
    anterior = ((estado.get(destino) or {}).get("plan")) or ""
    cambio_id = db.registrar_cambio_plan(
        destino=destino, plan_anterior=anterior, plan_nuevo=plan,
        detalle="aplicado a mano desde /entornos", ok=False, error="en curso")

    if destino == "db":
        res = render_admin.aplicar_plan_db(plan)
    else:
        # Los workers acompañan al plan salvo que se pida lo contrario: la
        # combinación "muchos workers, poca CPU" es la peor medida de todo
        # el informe de carga, y quedó puesta por olvido dos veces durante
        # las pruebas del 2026-09-10.
        workers = (render_planes.workers_para(plan)
                   if payload.get("ajustar_workers", True) else None)
        instancias = payload.get("instancias")
        res = render_admin.aplicar_plan_web(
            plan, instancias=int(instancias) if instancias else None, workers=workers)

    hechos = ", ".join(res.get("hechos") or []) or "sin cambios (ya estaba así)"
    db.actualizar_cambio_plan(cambio_id, ok=not res.get("error"),
                              detalle=f"a mano desde /entornos: {hechos}",
                              error=res.get("error", ""))
    if res.get("error"):
        raise HTTPException(502, res["error"])
    return {"ok": True, "hechos": res.get("hechos") or [], "cambio_id": cambio_id}


@app.post("/entornos/planes/programados")
def entornos_planes_programar(request: Request, payload: dict = Body(...)):
    """Alta de una regla semanal. Los días son ISO: 1 = lunes, 7 = domingo."""
    _exigir_planes(request)
    destino = payload.get("destino")
    plan = (payload.get("plan") or "").strip()
    hora = (payload.get("hora") or "").strip()
    dias = payload.get("dias") or []
    if destino not in ("web", "db"):
        raise HTTPException(400, "Destino inválido.")
    if not render_planes.buscar(destino, plan):
        raise HTTPException(400, f"El plan '{plan}' no está en el catálogo de Render.")
    import re
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora):
        raise HTTPException(400, "La hora tiene que ser HH:MM, de 00:00 a 23:59.")
    dias = [int(d) for d in dias if str(d).isdigit() and 1 <= int(d) <= 7]
    if not dias:
        raise HTTPException(400, "Elegí al menos un día.")
    regla_id = db.crear_plan_programado(
        destino=destino, dias=dias, hora=hora, plan=plan,
        instancias=int(payload["instancias"]) if payload.get("instancias") else None,
        ajustar_workers=bool(payload.get("ajustar_workers", True)),
        nota=(payload.get("nota") or "").strip()[:200])
    return {"id": regla_id}


@app.post("/entornos/planes/programados/{regla_id}/activo")
def entornos_planes_alternar(request: Request, regla_id: int, payload: dict = Body(...)):
    _exigir_planes(request)
    if not db.alternar_plan_programado(regla_id, bool(payload.get("activo"))):
        raise HTTPException(404, "No existe esa regla.")
    return {"ok": True}


@app.delete("/entornos/planes/programados/{regla_id}")
def entornos_planes_borrar(request: Request, regla_id: int):
    _exigir_planes(request)
    if not db.borrar_plan_programado(regla_id):
        raise HTTPException(404, "No existe esa regla.")
    return {"ok": True}


# ==================== Solapa "XSANDERS" (XSK) ====================
# Registro del kit de seguridad (PLAN_XSK.md, xsk/): avance del método,
# ranking de expuestos no corregidos y estado de la batería de tests. Es un
# LECTOR de xsk/proyectos/mitrabajo/ (archivos versionados en el repo); no
# corre nada ni guarda nada. Gate: el mismo de la landing (PIN o sesión de
# plataforma), y como toda /entornos, 404 en la demo -- los hallazgos
# abiertos son un manual de ataque hasta que se corrigen y no se muestran a
# un sindicato ni a un inversor.

def _exigir_xsanders(request: Request):
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")


@app.get("/api/entornos/xsanders")
def api_entornos_xsanders(request: Request, proyecto: str = "mitrabajo"):
    """El tablero de XSK de un proyecto, en una sola llamada."""
    _exigir_xsanders(request)
    try:
        return xsk_tablero.tablero(proyecto, fechas.hoy())
    except XSKErrorRegistro as e:
        # Un archivo del registro mal formado: se dice cuál, no se rompe la página.
        raise HTTPException(500, f"El registro de XSK tiene un archivo mal formado: {e}")


# ==================== Sala de mando (esquema físico vivo) ====================
# El esquema físico de la plataforma (esquema.py + templates/esquema.html):
# de dónde a dónde va un recibo, quién entrega, quién mira. Nació como boceto
# en papel de Sd (2026-09-21) y es una pieza de venta tanto como un mapa
# técnico. Los indicadores de arriba salen de la base de ESTE entorno y el
# semáforo general de Grafana; lo que no se puede leer se dice ("sin dato"),
# no se inventa. Mismo gate y misma regla que el resto de /entornos: 404 en
# la demo (con la portación viaja el código, no la landing).

def _esquema_datos(con_grafana: bool = False) -> dict:
    """Todo lo que la Sala de mando muestra vivo, en un dict serializable.
    `con_grafana` pide además el semáforo a Grafana Cloud (red): lo pide el
    JSON que el navegador refresca, no la página, para que un Grafana lento
    no demore el primer dibujo."""
    with db.get_session() as s:
        kpis = esquema.kpis(s)
    renov = observabilidad_panel.renovaciones()
    proximo = next((r for r in renov if r["dias"] >= 0), None) or (renov[0] if renov else None)
    try:
        t = xsk_tablero.tablero("mitrabajo", fechas.hoy())
        seguridad = dict(t["por_resolucion"], bloquean=len(t["bloquean"]))
    except Exception:                       # registro mal formado: la Sala no se cae por esto
        seguridad = None
    semaforo = None
    if con_grafana:
        # verde / amarillo / rojo / gris (sin reglas) según las alertas; None si
        # no está configurado o no respondió: el navegador lo muestra como "sin dato".
        try:
            if observabilidad_panel.configurado():
                semaforo = observabilidad_panel.ag.estado_alertas(
                    observabilidad_panel._cliente("GRAFANA_TOKEN_LECTURA"))["semaforo"]
        except Exception:
            semaforo = None
    return {
        "entorno": entorno.ENTORNO, "versiones": _versiones(), "urls": entorno.URLS, "kpis": kpis,
        "vencimiento": proximo, "seguridad": seguridad, "semaforo": semaforo,
        "telegram": telegram.configurado(),      # la Sala dibuja Telegram como activo o planeado
        "actualizado": fechas.ahora_con_segundos(),
    }


@app.get("/entornos/esquema", response_class=HTMLResponse)
def entornos_esquema(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    embebida = request.query_params.get("embebida") == "1"
    respuesta = templates.TemplateResponse("esquema.html", {
        "request": request, "datos": _esquema_datos(con_grafana=False),
        "marca_plataforma": db.marca_plataforma(),     # el logo de Colm3na en la cabecera
        # ?embebida=1: la pestaña Observabilidad de /entornos la muestra en un
        # iframe; sin el enlace "← Entornos" y con menos aire arriba.
        "embebida": embebida,
    })
    if embebida:
        # Las cabeceras de seguridad (H-0007) prohíben enmarcar CUALQUIER
        # página (X-Frame-Options DENY, frame-ancestors 'none'): el iframe de
        # la landing mostraba "refused to connect" (2026-09-21). Solo en modo
        # embebido, y solo desde el mismo origen, se permite el marco. El
        # middleware usa setdefault, así que lo que pone la ruta manda.
        respuesta.headers["X-Frame-Options"] = "SAMEORIGIN"
        respuesta.headers["Content-Security-Policy"] = CSP.replace(
            "frame-ancestors 'none'", "frame-ancestors 'self'")
    return respuesta


@app.get("/api/entornos/esquema")
def api_entornos_esquema(request: Request):
    """Lo mismo que dibuja la página, más el semáforo de Grafana. El
    navegador lo pide al abrir y cada minuto."""
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá a la landing.")
    return _esquema_datos(con_grafana=True)


# ==================== Solapa "Mapa funcional" ====================
# La plataforma por funcionalidad (app -> pestaña -> pantalla, rutas, código,
# tablas y servicios), leída del CÓDIGO DESPLEGADO por mapa_funcional.py. Es
# orientación, no verdad (lo dice la página). Generarlo lee ~100 archivos con
# ast (2-3 s en una PC, más con el medio núcleo de Pruebas): se arma una vez
# por proceso y queda en memoria; con cada deploy nace de nuevo con el código
# nuevo, y el botón "Actualizar" lo rehace a pedido.
_MAPA_FUNCIONAL: dict = {}
_MAPA_LOCK = threading.Lock()
PROMPT_MAPA_FUNCIONAL = "/recursos/prompt-mapa-funcional/archivo"


def _mapa_funcional(forzar: bool = False) -> dict:
    """Lo que queda en memoria es el HTML ya armado y COMPRIMIDO (`html_z`, unos
    cientos de KB) y el resumen, nunca el grafo de objetos ni los árboles de
    `ast`: el mapa se arma en un proceso aparte (`mapa_funcional.armar_aparte`) y
    el servidor solo recibe texto. Medido: de +46 MiB retenidos a ~1. Si el hijo
    no puede arrancar se arma acá, como antes."""
    with _MAPA_LOCK:
        if forzar or not _MAPA_FUNCIONAL:
            import zlib
            import mapa_funcional
            try:
                resumen, datos = mapa_funcional.armar_aparte()
            except Exception as e:
                print(f"[mapa-funcional] sin proceso aparte ({type(e).__name__}); se arma en el servidor")
                datos = mapa_funcional.armar()
                datos["generado"] = "Generado " + fechas.ahora_texto()
                resumen = mapa_funcional.resumen_de(datos)
            acciones = (
                '<a href="/entornos#mapa">← Entornos</a>'
                '<form method="post" action="/entornos/mapa/actualizar">'
                '<button type="submit" class="fuerte">Actualizar desde el código</button></form>'
                f'<a href="{PROMPT_MAPA_FUNCIONAL}" target="_blank" rel="noopener">Prompt para otros proyectos</a>')
            html = mapa_funcional.pagina(
                datos, _url_static("vendor/vis-network/vis-network.min.js"),
                _url_static("colmena_dorada.webp"), _url_static("fonts/barlow-condensed-bold.woff2"), acciones)
            _MAPA_FUNCIONAL.clear()
            _MAPA_FUNCIONAL["html_z"] = zlib.compress(html.encode("utf-8"), 6)
            _MAPA_FUNCIONAL["resumen"] = resumen
            del datos, html
        return _MAPA_FUNCIONAL


@app.get("/entornos/mapa", response_class=HTMLResponse)
def entornos_mapa(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    import zlib
    return HTMLResponse(zlib.decompress(_mapa_funcional()["html_z"]).decode("utf-8"))


@app.post("/entornos/mapa/actualizar")
def entornos_mapa_actualizar(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    _mapa_funcional(forzar=True)
    return RedirectResponse("/entornos/mapa", status_code=303)


@app.get("/api/entornos/mapa")
def api_entornos_mapa(request: Request):
    """Lo que muestra la tarjeta de la pestaña: cuándo se generó y cuánto hay."""
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá a la landing.")
    return _mapa_funcional()["resumen"]


# ==================== Solapa "Herramientas" ====================
# Asistentes de la implementación (2026-10-13, pedido de SDN): desarrollos
# chicos que ayudan a poner en marcha un sindicato y no van en las apps de
# sindicato ni de trabajador. Viven donde vive /entornos (local y Pruebas, 404
# en Demo) y con su misma puerta. La primera es la Calculadora bancaria: el
# recibo que corresponde según la grilla de La Bancaria (grilla_bancaria.py),
# la comparación con un recibo real cargado a mano y los casos guardados para
# revisarlos. Los cálculos los hace el servidor: el navegador solo los muestra.
HERRAMIENTA_BANCARIA = "bancaria"


def _exigir_herramientas(request: Request) -> str:
    """Puerta de las API de Herramientas. Devuelve quién está (para guardar
    casos y cambios de estado): el usuario de plataforma, o "pase" si entró
    con el PIN de la transición."""
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá a la landing.")
    sesion = sesion_actual(request, "plataforma")
    return (sesion or {}).get("ident") or ("plataforma" if sesion else "pase")


@app.get("/entornos/herramientas/calculadora-bancaria", response_class=HTMLResponse)
def entornos_calculadora_bancaria(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("calculadora_bancaria.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "estados": db.ESTADOS_CASO,
    })


def _importmap_calculadora_v2() -> str:
    """El importmap de la Calculadora bancaria v2: el mismo esquema que la v2
    del Panel (`_importmap_panel_v2`), con sus módulos como `calc/<nombre>`.
    Cada uno sale con su sello ?v=; un archivo nuevo de static/calc_v2/ entra
    solo, y test_calculadora_bancaria_v2.py exige que todo import resuelva."""
    import json
    imports = {nombre: _url_static(ruta) for nombre, ruta in _VENDOR_PANEL_V2.items()}
    for js in sorted((Path("static") / "calc_v2").glob("*.js")):
        imports[f"calc/{js.stem}"] = _url_static(f"calc_v2/{js.name}")
    return json.dumps({"imports": imports}, ensure_ascii=False)


@app.get("/entornos/herramientas/calculadora-bancaria-v2", response_class=HTMLResponse)
def entornos_calculadora_bancaria_v2(request: Request):
    """La Calculadora bancaria v2: la misma herramienta, con la interfaz en
    Preact y el movimiento de la plataforma. Usa las MISMAS rutas que la v1
    (no hay cálculo nuevo) y convive con ella, con un enlace de ida y vuelta,
    hasta que SDN decida reemplazarla. Misma puerta que la v1."""
    import json
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    mapa = _importmap_calculadora_v2()
    return templates.TemplateResponse("calculadora_bancaria_v2.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "estados": json.dumps(list(db.ESTADOS_CASO)),
        "importmap": mapa, "precarga": list(json.loads(mapa)["imports"].values()),
    })


# ---------------------------------------------------------------- grillas en la base
_GRILLAS_SELLO = {"sello": None, "revisado": 0.0}
_GRILLAS_LOCK = threading.Lock()
GRILLAS_REVISION_S = 60          # cada cuánto un proceso mira si cambió algo


def _refrescar_grillas(forzar: bool = False) -> None:
    """Deja `grilla_bancaria` con las grillas publicadas en la base. Con
    `forzar` siembra desde data/ lo que falte (arranque). Si no, solo mira el
    sello como mucho cada GRILLAS_REVISION_S segundos por proceso (Render
    corre varios workers: cada uno se entera solo). Si la base no responde
    deja lo que ya había: la calculadora no depende de este refresco."""
    import time
    ahora = time.monotonic()
    if not forzar and ahora - _GRILLAS_SELLO["revisado"] < GRILLAS_REVISION_S:
        return
    with _GRILLAS_LOCK:
        if not forzar and time.monotonic() - _GRILLAS_SELLO["revisado"] < GRILLAS_REVISION_S:
            return
        _GRILLAS_SELLO["revisado"] = time.monotonic()    # también si falla: no se insiste en cada pedido
        if forzar:
            db.sembrar_grillas()
        sello = db.sello_grillas()
        if forzar or sello != _GRILLAS_SELLO["sello"]:
            publicadas = db.grillas_publicadas()
            if publicadas:
                grilla_bancaria.registrar(publicadas)
            _GRILLAS_SELLO["sello"] = sello


def _grillas_al_dia() -> None:
    try:
        _refrescar_grillas()
    except Exception as e:
        print(f"[grillas] no se pudo refrescar ({type(e).__name__}: {e})")



@app.get("/api/entornos/herramientas/bancaria/opciones")
def api_bancaria_opciones(request: Request, periodo: str = ""):
    _exigir_herramientas(request)
    _grillas_al_dia()
    try:
        return grilla_bancaria.opciones(periodo)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/entornos/herramientas/bancaria/calcular")
def api_bancaria_calcular(request: Request, payload: dict = Body(...)):
    """El recibo esperado y, si vino el recibo real, la comparación."""
    _exigir_herramientas(request)
    _grillas_al_dia()
    try:
        esperado = grilla_bancaria.calcular_recibo(payload.get("entrada") or {})
        real = payload.get("real")
        return {"esperado": esperado,
                "comparacion": grilla_bancaria.comparar(esperado, real) if real else None}
    except ValueError as e:
        raise HTTPException(422, str(e))


LEER_MAX_BYTES = 10 * 1024 * 1024


@app.post("/api/entornos/herramientas/bancaria/leer")
async def api_bancaria_leer(request: Request, archivo: UploadFile = File(...)):
    """Lee un recibo real con la IA (el mismo extractor y el mismo enmascarado
    que /api/leer) y lo devuelve ubicado en los renglones de la calculadora,
    para revisarlo en "Chequear recibo". No se guarda el archivo ni el nombre
    o CUIL leídos: solo vuelven importes. La llamada se paga y queda en Uso de
    IA de /plataforma con tipo "herramienta"."""
    _exigir_herramientas(request)
    await run_in_threadpool(_grillas_al_dia)
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(422, "El archivo está vacío.")
    if len(contenido) > LEER_MAX_BYTES:
        raise HTTPException(422, "El archivo pasa de 10 MB.")
    conocidos = None if preparacion.modo() == "apagado" else preparacion.E.Conocidos()
    prep = await _preparar_para_ia(contenido, archivo.content_type, conocidos, None, "herramienta")
    try:
        recibo, uso = await run_in_threadpool(extraer, contenido, archivo.content_type,
                                              db.modelo_ia("recibos"), **_para_la_ia(prep))
    except Exception as e:
        _registrar_uso_fallido(e, None, "", "herramienta")
        raise HTTPException(422, "No se pudo leer el recibo. Probá con otra foto o el PDF original.")
    db.registrar_uso_ia(None, "", "herramienta", uso["modelo"], uso["tokens_entrada"],
                        uso["tokens_salida"], uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
    leido = grilla_bancaria.mapear_recibo_leido(recibo)
    periodo = recibo.get("periodo") if recibo.get("periodo") in grilla_bancaria.GRILLAS else ""
    return {**leido, "periodo": recibo.get("periodo") or "",
            "categorias": grilla_bancaria.categorias_por_basico(leido["renglones"].get("BAS"), periodo),
            "banco": (recibo.get("empleador") or {}).get("nombre") or "",
            "confianza": recibo.get("confianza") or "",
            "mock": os.getenv("MOCK_EXTRACTOR") == "1"}


@app.post("/api/entornos/herramientas/bancaria/casos")
def api_bancaria_guardar_caso(request: Request, payload: dict = Body(...)):
    """Guarda un caso. El esperado y las diferencias se recalculan acá con la
    entrada: no se guarda lo que diga el navegador."""
    quien = _exigir_herramientas(request)
    _grillas_al_dia()
    entrada = payload.get("entrada") or {}
    real = payload.get("real") or {}
    try:
        esperado = grilla_bancaria.calcular_recibo(entrada)
        comparacion = grilla_bancaria.comparar(esperado, real)
    except ValueError as e:
        raise HTTPException(422, str(e))
    nota = str(payload.get("nota") or "").strip()[:4000]
    banco = str(payload.get("banco") or "").strip()[:120]
    if not nota and not comparacion["renglones"] and not comparacion["totales"] and not comparacion["extras"]:
        raise HTTPException(422, "Cargá algo del recibo real o escribí una nota: un caso vacío no sirve para revisar.")
    caso_id = db.guardar_caso_herramienta(
        herramienta=HERRAMIENTA_BANCARIA, quien=quien, grilla=esperado["periodo"], banco=banco, nota=nota,
        entrada=entrada, esperado=esperado, real=real, diferencias=comparacion,
        distintos=comparacion["distintos"])
    return {"ok": True, "id": caso_id}


def _caso_resumen(c) -> dict:
    return {"id": c.id, "creado": c.creado, "quien": c.quien, "grilla": c.grilla, "banco": c.banco,
            "nota": c.nota, "distintos": c.distintos, "estado": c.estado,
            "estado_cambiado": c.estado_cambiado, "estado_quien": c.estado_quien,
            "categoria": (c.esperado.get("renglones") or [{}])[0].get("nota", ""),
            "neto": (c.esperado.get("totales") or {}).get("neto")}


@app.get("/api/entornos/herramientas/bancaria/casos")
def api_bancaria_casos(request: Request):
    _exigir_herramientas(request)
    return {"casos": [_caso_resumen(c) for c in db.casos_herramienta(HERRAMIENTA_BANCARIA)],
            "estados": db.ESTADOS_CASO}


@app.get("/api/entornos/herramientas/bancaria/casos/{caso_id}")
def api_bancaria_caso(request: Request, caso_id: int):
    _exigir_herramientas(request)
    c = db.caso_herramienta(HERRAMIENTA_BANCARIA, caso_id)
    if not c:
        raise HTTPException(404, "No existe ese caso.")
    return {**_caso_resumen(c), "entrada": c.entrada, "esperado": c.esperado, "real": c.real,
            "diferencias": c.diferencias}


@app.post("/api/entornos/herramientas/bancaria/casos/{caso_id}/estado")
def api_bancaria_caso_estado(request: Request, caso_id: int, payload: dict = Body(...)):
    quien = _exigir_herramientas(request)
    try:
        if not db.cambiar_estado_caso(HERRAMIENTA_BANCARIA, caso_id, str(payload.get("estado") or ""), quien):
            raise HTTPException(404, "No existe ese caso.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.get("/entornos/herramientas/bancaria/casos.csv")
def entornos_bancaria_casos_csv(request: Request):
    """Todos los casos, uno por renglón comparado (más uno por caso sin
    renglones), para analizarlos en una planilla."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    import csv
    import io
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    w.writerow(["caso", "creado", "quien", "estado", "grilla", "banco", "categoria", "renglon", "concepto",
                "esperado", "otros", "real", "diferencia", "coincide", "nota"])
    for c in db.casos_herramienta(HERRAMIENTA_BANCARIA):
        r = _caso_resumen(c)
        base = [c.id, c.creado, c.quien, c.estado, c.grilla, c.banco, r["categoria"]]
        # "otros": lo que no es de convenio, sumado a la par (grilla_bancaria.otros_del_recibo).
        filas = [[d["codigo"], d["concepto"], d["esperado"], d.get("otros", ""), d["real"], d["diferencia"],
                  d["coincide"]] for d in (c.diferencias.get("renglones") or [])]
        filas += [["TOTAL", d["total"], d["esperado"], d.get("otros", ""), d["real"], d["diferencia"], d["coincide"]]
                  for d in (c.diferencias.get("totales") or [])]
        filas += [["EXTRA", f"{e['concepto']} ({e['seccion']})", "", e["importe"], e["importe"], "", "sin chequear"]
                  for e in (c.diferencias.get("extras") or [])]
        for f in filas or [["", "", "", "", "", "", ""]]:
            w.writerow(base + f + [c.nota])
    contenido = "﻿" + salida.getvalue()      # BOM: Excel lo abre con tildes
    return BinResponse(contenido.encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="casos-calculadora-bancaria-{fechas.hoy_texto()}.csv"'})


# ==================== Herramientas: Convenio y escalas — actualización de la grilla ====================
# PLAN_CONVENIO_ESCALAS.md, bloque 5 (D9, D19, D23). El proceso diario que busca
# la grilla nueva en labancaria.org, la lee dos veces con la IA, la controla y la
# publica sola (escalas_proceso.py) y la vista de estado donde el equipo de
# Colm3na resuelve una retenida. La página tiene la estética de /entornos y es
# una sola página para que, cuando la herramienta pase al panel del sindicato
# (D23), mudarla sea mover la página y sus rutas.
HERRAMIENTA_ESCALAS = escalas_proceso.HERRAMIENTA
# Un id de la ruta tiene que caber en int4 (la columna): uno mayor daba 500 en la base.
from typing import Annotated as _Annotated, Any  # noqa: E402
IdEscalas = _Annotated[int, RutaFastAPI(ge=1, le=2147483647)]


@app.on_event("startup")
def _startup_escalas():
    """El hilo de la actualización de grillas: solo con ESCALAS_AUTO=1 y en
    Pruebas. Nunca tumba el arranque."""
    try:
        escalas_proceso.arrancar(entorno.ENTORNO)
    except Exception as e:
        print(f"[escalas] no arrancó ({type(e).__name__}: {e})")


@app.get("/entornos/herramientas/convenio-escalas/estado", response_class=HTMLResponse)
def entornos_escalas_estado(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("escalas_estado.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
    })


@app.get("/entornos/herramientas/convenio-escalas/preguntas", response_class=HTMLResponse)
def entornos_escalas_preguntas(request: Request):
    """Curar las preguntas frecuentes del convenio (D41): misma puerta que la vista de estado."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("escalas_preguntas.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
    })


def _grilla_sin_pesos(g: dict) -> dict:
    """Una fila de listar_grillas para la vista: sin la segunda lectura entera (pesa
    ~17 KB y solo se usa en el detalle)."""
    c = dict(g.get("controles") or {})
    c.pop("lectura_b", None)
    return {**g, "controles": c}


@app.get("/api/entornos/herramientas/escalas/grillas")
def api_escalas_grillas(request: Request):
    _exigir_herramientas(request)
    ok_ia, motivo_ia = escalas_lectura.disponible()
    ensayos = [{"id": c.id, "creado": c.creado, "quien": c.quien, "periodo": c.grilla, "distintos": c.distintos,
                "estado": c.estado, "celdas": (c.esperado or {}).get("celdas"),
                "distintas_a": ((c.real or {}).get("lectura_a") or {}).get("distintas"),
                "distintas_b": ((c.real or {}).get("lectura_b") or {}).get("distintas"),
                "ia": (c.real or {}).get("ia"), "segundos": (c.real or {}).get("segundos")}
               for c in db.casos_herramienta(HERRAMIENTA_ESCALAS)]
    return {
        "grillas": [_grilla_sin_pesos(g) for g in db.listar_grillas()],
        "novedades": db.listar_novedades(),
        "actualizacion": db.estado_de_actualizacion(),
        "ensayos": ensayos,
        "tarea": escalas_proceso.tarea_actual(),
        "config": {"auto": escalas_proceso.debe_correr(entorno.ENTORNO)[0], "motivo_auto": escalas_proceso.debe_correr(entorno.ENTORNO)[1],
                   "horas": escalas_proceso.horas(), "modelo": db.modelo_ia("grilla_salarial"),
                   "ia_disponible": ok_ia, "motivo_ia": motivo_ia, "tolerancias": escalas_controles.TOLERANCIAS},
    }


@app.get("/api/entornos/herramientas/escalas/grillas/{grilla_id}")
def api_escalas_grilla(request: Request, grilla_id: IdEscalas):
    _exigir_herramientas(request)
    g = db.grilla_completa(grilla_id)
    if not g or g["convenio"] != db.CONVENIO_BANCARIO:
        raise HTTPException(404, "No existe esa grilla.")
    valores = {c["ruta"]: c for c in escalas_controles.celdas(g["contenido"])}
    return {**g, "celdas_con_etiqueta": {r: c["etiqueta"] for r, c in valores.items()}}


@app.post("/api/entornos/herramientas/escalas/grillas/{grilla_id}/corregir")
def api_escalas_corregir(request: Request, grilla_id: IdEscalas, payload: dict = Body(...)):
    """Corrige celdas de una retenida y vuelve a pasar los controles que no dependen de la
    doble lectura. Queda registrado quién y cuándo."""
    quien = _exigir_herramientas(request)
    cambios = payload.get("cambios")
    if not isinstance(cambios, list) or not cambios:
        raise HTTPException(422, "No hay correcciones.")
    try:
        return escalas_proceso.corregir(grilla_id, cambios, quien, str(payload.get("nota") or "")[:500])
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/entornos/herramientas/escalas/grillas/{grilla_id}/publicar")
def api_escalas_publicar(request: Request, grilla_id: IdEscalas, payload: dict = Body(default={})):
    quien = _exigir_herramientas(request)
    try:
        return escalas_proceso.publicar_a_mano(grilla_id, quien, str(payload.get("nota") or "")[:500])
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/entornos/herramientas/escalas/grillas/{grilla_id}/descartar")
def api_escalas_descartar(request: Request, grilla_id: IdEscalas, payload: dict = Body(default={})):
    quien = _exigir_herramientas(request)
    if not db.descartar_grilla(grilla_id, quien, str(payload.get("nota") or "")[:500]):
        raise HTTPException(404, "No existe esa grilla o ya no está retenida.")
    return {"ok": True}


def _lanzar_escalas(nombre: str, funcion, *args) -> dict:
    """Una lectura tarda minutos: se lanza en segundo plano. Una sola por proceso, y
    como mucho una por minuto entre todas las instancias (cada una gasta IA)."""
    if not db.reclamar_aviso_diario("escalas-manual", fechas.ahora().strftime("%Y-%m-%d %H:%M")):
        raise HTTPException(429, "Ya se lanzó una lectura hace menos de un minuto.")
    if not escalas_proceso.lanzar(nombre, funcion, *args):
        raise HTTPException(409, "Ya hay una lectura en curso.")
    return {"ok": True, "lanzada": nombre}


@app.post("/api/entornos/herramientas/escalas/buscar")
def api_escalas_buscar(request: Request, payload: dict = Body(default={})):
    """«Buscar ahora»: una pasada completa del proceso, en segundo plano. Con `periodo`
    vuelve a leer la nota de ese mes aunque ya tenga una grilla o haya agotado los
    intentos."""
    _exigir_herramientas(request)
    periodo = str(payload.get("periodo") or "") or None
    if periodo and not re.fullmatch(r"\d{4}-\d{2}", periodo):
        raise HTTPException(422, "Período inválido.")
    return _lanzar_escalas("buscar", escalas_proceso.pasada, None, periodo)


@app.post("/api/entornos/herramientas/escalas/ensayo")
def api_escalas_ensayo(request: Request, payload: dict = Body(...)):
    """El ensayo de lectura: lee la nota de un período que ya tiene grilla publicada y la
    compara celda por celda, sin publicar nada."""
    quien = _exigir_herramientas(request)
    periodo = str(payload.get("periodo") or "")
    if not re.fullmatch(r"\d{4}-\d{2}", periodo):
        raise HTTPException(422, "Período inválido.")
    if not db.grilla_publicada(periodo):
        raise HTTPException(422, f"No hay una grilla publicada de {periodo} con qué comparar.")
    ok, motivo = escalas_lectura.disponible()
    if not ok:
        raise HTTPException(503, f"No se puede leer: {motivo}")
    return _lanzar_escalas("ensayo", escalas_proceso.ensayo, periodo, quien)


@app.get("/api/entornos/herramientas/escalas/ensayos/{caso_id}")
def api_escalas_ensayo_detalle(request: Request, caso_id: IdEscalas):
    _exigir_herramientas(request)
    c = db.caso_herramienta(HERRAMIENTA_ESCALAS, caso_id)
    if not c:
        raise HTTPException(404, "No existe ese ensayo.")
    return {"id": c.id, "creado": c.creado, "quien": c.quien, "periodo": c.grilla, "entrada": c.entrada,
            "esperado": c.esperado, "real": c.real, "diferencias": c.diferencias, "distintos": c.distintos}


@app.get("/api/entornos/herramientas/escalas/estado")
def api_escalas_estado_consulta(request: Request):
    """Lo que la consulta (bloques 2 y 3) necesita para decir «hay una actualización
    publicada el dd/mm, la estamos cargando»: solo de la base, nunca llama al sitio."""
    _exigir_herramientas(request)
    return db.estado_de_actualizacion()


# ==================== Herramientas: Asistente de trámites ====================
# PLAN_ASISTENTE_TRAMITES.md. La IA propone (asistente_tramites_ia), el motor
# puro decide (asistente_tramites); acá solo viven la puerta, el sindicato
# elegido, el registro del uso de IA y los casos guardados.
HERRAMIENTA_ASISTENTE = "asistente_tramites"
API_ASISTENTE = "/api/entornos/herramientas/asistente"


def _importmap_asistente_tramites() -> str:
    """Mismo esquema que la Calculadora v2: módulos `asistente/<nombre>` desde
    static/asistente_tramites/, cada uno con su sello; un archivo nuevo entra solo."""
    import json
    imports = {nombre: _url_static(ruta) for nombre, ruta in _VENDOR_PANEL_V2.items()}
    for js in sorted((Path("static") / "asistente_tramites").glob("*.js")):
        imports[f"asistente/{js.stem}"] = _url_static(f"asistente_tramites/{js.name}")
    return json.dumps({"imports": imports}, ensure_ascii=False)


@app.get("/entornos/herramientas/asistente-tramites", response_class=HTMLResponse)
def entornos_asistente_tramites(request: Request):
    """El Asistente de trámites: del relato del sindicato al circuito, la
    instrucción, la vista previa y el JSON importable. Misma puerta que la
    Calculadora (landing + pase); 404 en Demo."""
    import json
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    mapa = _importmap_asistente_tramites()
    return templates.TemplateResponse("asistente_tramites.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "estados": json.dumps(list(db.ESTADOS_CASO)),
        "importmap": mapa, "precarga": list(json.loads(mapa)["imports"].values()),
    })


def _sindicatos_para_asistente() -> list:
    return [{"id": s["id"], "nombre": s["nombre"]} for s in db.sindicatos_para_asistente()]


def _sindicato_para_asistente(sindicato_id) -> dict | None:
    """Lo que el motor necesita del sindicato elegido (D6): módulos
    encendidos, seccionales y áreas con su seccional. None si no se eligió
    ninguno o el id no existe."""
    try:
        sid = int(sindicato_id or 0)
    except (TypeError, ValueError):
        return None
    if not sid:
        return None
    nombre = next((s["nombre"] for s in _sindicatos_para_asistente() if s["id"] == sid), None)
    if nombre is None:
        return None
    seccionales = db.seccionales_del_sindicato(sid)
    # Desde 2026-10-28 (V7): además las listas cargadas y los formularios
    # que ya existen, con ids, para el veredicto y el importador.
    return {"id": sid, "nombre": nombre, "modulos": db.modulos_habilitados(sid),
            "seccionales": [s["nombre"] for s in seccionales],
            "seccionales_detalle": [{"id": s["id"], "nombre": s["nombre"], "ve_todas": bool(s.get("ve_todas"))}
                                    for s in seccionales],
            "areas": [{"id": a["id"], "nombre": a["nombre"], "seccional": a["seccional"], "seccional_id": a["seccional_id"]}
                      for a in db.areas_del_sindicato(sid) if a["activo"]],
            "listas": [{"plantilla": l["plantilla"], "nombre": l["nombre"], "seccional": l["seccional"], "filas": l["filas"]}
                       for l in db.listas_del_sindicato(sid)],
            "formularios": db.formularios_para_asistente(sid)}


@app.get(API_ASISTENTE + "/catalogo")
def api_asistente_catalogo(request: Request):
    """Todo lo que la pantalla necesita para andar sin IA."""
    _exigir_herramientas(request)
    return {**asistente_tramites.catalogo(), "sindicatos": _sindicatos_para_asistente(),
            "ia": asistente_tramites_ia.disponible(), "estados_caso": list(db.ESTADOS_CASO)}


def _registrar_uso_asistente(uso: dict | None, sindicato_id) -> None:
    if uso:
        db.registrar_uso_ia(sindicato_id or None, "", "herramienta", uso["modelo"],
                            uso["tokens_entrada"], uso["tokens_salida"], uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))


@app.post(API_ASISTENTE + "/entender")
def api_asistente_entender(request: Request, payload: dict = Body(...)):
    """La IA lee el relato y PROPONE; lo que vuelve ya pasó por el saneo del
    motor. Sin cliente configurado, {"disponible": false} y la pantalla sigue a
    mano. La llamada se paga y queda en Uso de IA con tipo "herramienta"."""
    _exigir_herramientas(request)
    if not asistente_tramites_ia.disponible():
        return {"disponible": False}
    sind = _sindicato_para_asistente(payload.get("sindicato_id"))
    sid = sind["id"] if sind else None
    try:
        propuesta, uso = asistente_tramites_ia.entender(str(payload.get("relato") or ""),
                                                         db.modelo_ia("asistente_tramites"))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except asistente_tramites_ia.ErrorModelo as e:
        _registrar_uso_asistente(getattr(e, "uso", None), sid)
        raise HTTPException(502, "No se pudo analizar el relato. Probá de nuevo o seguí sin IA.")
    _registrar_uso_asistente(uso, sid)
    return {"disponible": True, "propuesta": propuesta, "uso": uso}


def _resolver_pedido(payload: dict) -> tuple:
    """(entrada saneada, sindicato elegido o None, resultado del motor)."""
    entrada = asistente_tramites.sanear_propuesta(payload.get("entrada"))
    sind = _sindicato_para_asistente(payload.get("sindicato_id"))
    return entrada, sind, asistente_tramites.resolver(entrada, sind)


@app.post(API_ASISTENTE + "/resolver")
def api_asistente_resolver(request: Request, payload: dict = Body(...)):
    """El motor puro: lo que la pantalla muestra en Resultado. Se recalcula
    en cada cambio de respuesta; sin IA."""
    _exigir_herramientas(request)
    entrada, sind, resultado = _resolver_pedido(payload)
    return {"entrada": entrada, "sindicato": sind, "resultado": resultado}


def _caso_asistente_resumen(c) -> dict:
    return {"id": c.id, "creado": c.creado, "quien": c.quien, "nota": c.nota, "estado": c.estado,
            "estado_cambiado": c.estado_cambiado, "estado_quien": c.estado_quien,
            "nombre": (c.entrada or {}).get("nombre", ""), "codigo": (c.esperado or {}).get("codigo", ""),
            "sindicato": ((c.entrada or {}).get("sindicato") or {}).get("nombre", ""),
            "sindicato_id": ((c.entrada or {}).get("sindicato") or {}).get("id"),
            "veredicto": ((c.esperado or {}).get("veredicto") or {}).get("conclusion", ""),
            "titular": ((c.esperado or {}).get("veredicto") or {}).get("titular", ""),
            "importaciones": list((c.diferencias or {}).get("importaciones") or []),
            "brechas": [b["clave"] for b in (c.diferencias.get("brechas") or [])], "distintos": c.distintos}


@app.post(API_ASISTENTE + "/casos")
def api_asistente_guardar_caso(request: Request, payload: dict = Body(...)):
    """Guarda un caso: la entrada, el resultado RECALCULADO acá y el JSON.
    No se guarda lo que diga el navegador. Sin nombres de personas: el
    relato es del trámite."""
    quien = _exigir_herramientas(request)
    entrada, sind, resultado = _resolver_pedido(payload)
    if not entrada["nombre"] and not entrada["relato"]:
        raise HTTPException(422, "Un caso sin nombre ni relato no sirve para revisar.")
    nota = str(payload.get("nota") or "").strip()[:4000]
    brechas = [{"clave": k, "nivel": asistente_tramites.BRECHAS[k]["nivel"]} for k in resultado["brechas"]]
    caso_id = db.guardar_caso_herramienta(
        herramienta=HERRAMIENTA_ASISTENTE, quien=quien, nota=nota,
        entrada={**entrada, "sindicato": sind}, esperado={k: v for k, v in resultado.items() if k != "json"},
        real=resultado["json"], diferencias={"brechas": brechas}, distintos=len(brechas))
    return {"ok": True, "id": caso_id}


@app.post(API_ASISTENTE + "/casos/{caso_id}")
def api_asistente_actualizar_caso(request: Request, caso_id: int, payload: dict = Body(...)):
    """Guardar un trámite ya guardado lo ACTUALIZA (V1): misma entrada,
    resultado recalculado acá. Conserva el estado y las importaciones
    registradas."""
    _exigir_herramientas(request)
    c = db.caso_herramienta(HERRAMIENTA_ASISTENTE, caso_id)
    if not c:
        raise HTTPException(404, "No existe ese caso.")
    entrada, sind, resultado = _resolver_pedido(payload)
    if not entrada["nombre"] and not entrada["relato"]:
        raise HTTPException(422, "Un caso sin nombre ni relato no sirve para revisar.")
    nota = str(payload.get("nota") if payload.get("nota") is not None else c.nota or "").strip()[:4000]
    brechas = [{"clave": k, "nivel": asistente_tramites.BRECHAS[k]["nivel"]} for k in resultado["brechas"]]
    db.actualizar_caso_herramienta(
        HERRAMIENTA_ASISTENTE, caso_id, nota=nota,
        entrada={**entrada, "sindicato": sind}, esperado={k: v for k, v in resultado.items() if k != "json"},
        real=resultado["json"], diferencias={**(c.diferencias or {}), "brechas": brechas}, distintos=len(brechas))
    return {"ok": True, "id": caso_id}


def _codigo_libre(codigo: str, tomados: set) -> str:
    """Un código que no exista en el sindicato: KE27, KE27B, KE27C… (V6)."""
    base = (codigo or "NUEVO")[:6]
    if base not in tomados:
        return base
    for letra in "BCDEFGHJKLMNPQRSTUVWXYZ":
        c = (base[:5] + letra)
        if c not in tomados:
            return c
    return base + "2"


def _importar_tramite(entrada: dict, sind: dict, resultado: dict, ensayo: bool) -> dict:
    """Crea los tipos de trámite COMO BORRADOR en el sindicato elegido (V6):
    primero los encadenados, después el principal; destino, mapa y pase
    resueltos por nombre (plan_importacion), lo que no se resolvió queda
    para completar en el constructor. Con `ensayo`, no escribe nada y
    devuelve lo mismo que haría. Si una creación falla a mitad, se borran
    las que ya se crearon en esta misma importación."""
    import copy
    plan = resultado["importacion"]
    por_clave = {f["clave"]: f for f in plan["formularios"]}
    sec_id = {s["nombre"]: s["id"] for s in sind.get("seccionales_detalle") or []}
    tomados = {f["codigo"] for f in sind.get("formularios") or []}
    forms = sorted(resultado["formularios"], key=lambda f: 0 if f["clave"] != "principal" else 1)
    creados, pendientes, ids = [], [], []
    pendientes += [f"Crear {x}" for x in plan["faltan"]]
    pendientes += [f"Habilitar el módulo {asistente_tramites.MODULOS_NOMBRE.get(m, m)} (plataforma)" for m in plan["modulos_faltan"]]
    v = resultado["veredicto"]
    if v.get("lista") and v.get("lista_cargada") is False:
        pendientes.append(f"Cargar la lista «{listas_mod.PLANTILLAS[v['lista']]['nombre']}» en Listas")
    if v.get("previo") and not v["previo"].get("existe"):
        pendientes.append(f"Construir antes el formulario «{v['previo']['nombre']}»")
    try:
        for f in forms:
            p = por_clave[f["clave"]]
            campos = _campos_tramite_validos(copy.deepcopy(f["campos"]), borrador=True)
            for c in f["campos"]:
                for k, rot in (("x_pendiente", "control que no existe"), ("x_regla", "regla sin fórmula"), ("x_funcion_nueva", "función a desarrollar")):
                    if c.get(k):
                        pendientes.append(f"«{c['etiqueta']}»: {rot}: {c[k]}")
            requisitos = validaciones_tramite.requisitos_saneados(f.get("requisitos") or [], campos)
            codigo = _codigo_libre(f["codigo"], tomados)
            tomados.add(codigo)
            mapa = {sec_id[m["seccional"]]: m["area_id"] for m in p["mapa"]
                    if m.get("area_id") and m["seccional"] in sec_id}
            pase = [x["area_id"] for x in p["pase"] if x.get("area_id")]
            fila = {"clave": f["clave"], "titulo": f["titulo"], "codigo": codigo, "id": None,
                    "preguntas": sum(1 for c in campos if c["tipo_dato"] != "separador" and not validaciones_tramite.ingreso_de(c)),
                    "destino": {**p["destino"]}, "mapa": f"{len(mapa)} de {len(p['mapa'])}" if p["mapa"] else "",
                    "pase": f"{len(pase)} de {len(p['pase'])}" if p["pase"] else "",
                    "requisitos": len(requisitos), "solo_encadenado": bool(f.get("x_solo_encadenado"))}
            if f.get("x_solo_encadenado"):
                pendientes.append(f"«{f['titulo']}» se manda desde el chat: dejarlo activo y titularlo «(solo si te lo pide el sindicato)»")
            if not ensayo:
                tid = db.crear_tipo_tramite(sind["id"], f["titulo"], codigo, campos, [],
                                            area_destino_default_id=p["destino"].get("area_id"),
                                            seccional_id=None, permite_pase=bool(pase),
                                            requisitos=requisitos, borrador=True)
                ids.append(tid)
                fila["id"] = tid
                if mapa:
                    db.set_destinos_tipo_tramite(tid, mapa, sind["id"])
                if pase:
                    db.set_areas_de_pase(tid, pase, sind["id"])
            creados.append(fila)
    except Exception:
        for tid in ids:
            db.borrar_tipo_tramite(tid, sind["id"])
        raise
    return {"ensayo": ensayo, "sindicato": {"id": sind["id"], "nombre": sind["nombre"]},
            "creados": creados, "pendientes": list(dict.fromkeys(pendientes))}


@app.post(API_ASISTENTE + "/importar")
def api_asistente_importar(request: Request, payload: dict = Body(...)):
    """Importa el trámite al sindicato elegido como BORRADOR (V6). Con
    `ensayo: true` solo dice qué haría. Si viene `caso_id`, la importación
    queda registrada en el caso (quién, cuándo, qué ids) y el caso pasa a
    «aplicado». El sindicato sale del caso, no de la sesión: es una
    herramienta de plataforma."""
    quien = _exigir_herramientas(request)
    entrada, sind, resultado = _resolver_pedido(payload)
    if not sind:
        raise HTTPException(422, "Elegí el sindicato al que se importa.")
    if not any(c["tipo_dato"] != "separador" and c["etiqueta"] and not validaciones_tramite.ingreso_de(c)
               for c in resultado["formularios"][0]["campos"]):
        raise HTTPException(422, "El formulario no tiene preguntas todavía.")
    ensayo = bool(payload.get("ensayo"))
    salida = _importar_tramite(entrada, sind, resultado, ensayo)
    caso_id = payload.get("caso_id")
    if not ensayo and caso_id:
        c = db.caso_herramienta(HERRAMIENTA_ASISTENTE, int(caso_id))
        if c:
            registro = {"cuando": fechas.ahora_con_segundos(), "quien": quien, "sindicato_id": sind["id"],
                        "sindicato": sind["nombre"],
                        "tipos": [{"id": x["id"], "titulo": x["titulo"], "codigo": x["codigo"]} for x in salida["creados"]]}
            dif = dict(c.diferencias or {})
            dif["importaciones"] = list(dif.get("importaciones") or []) + [registro]
            db.actualizar_caso_herramienta(HERRAMIENTA_ASISTENTE, c.id, diferencias=dif)
            db.cambiar_estado_caso(HERRAMIENTA_ASISTENTE, c.id, "aplicado", quien)
            salida["caso_id"] = c.id
    return salida


@app.get(API_ASISTENTE + "/casos")
def api_asistente_casos(request: Request):
    _exigir_herramientas(request)
    return {"casos": [_caso_asistente_resumen(c) for c in db.casos_herramienta(HERRAMIENTA_ASISTENTE)],
            "estados": db.ESTADOS_CASO}


@app.get(API_ASISTENTE + "/casos/{caso_id}")
def api_asistente_caso(request: Request, caso_id: int):
    _exigir_herramientas(request)
    c = db.caso_herramienta(HERRAMIENTA_ASISTENTE, caso_id)
    if not c:
        raise HTTPException(404, "No existe ese caso.")
    return {**_caso_asistente_resumen(c), "entrada": c.entrada, "resultado": {**c.esperado, "json": c.real}}


@app.post(API_ASISTENTE + "/casos/{caso_id}/estado")
def api_asistente_caso_estado(request: Request, caso_id: int, payload: dict = Body(...)):
    quien = _exigir_herramientas(request)
    try:
        if not db.cambiar_estado_caso(HERRAMIENTA_ASISTENTE, caso_id, str(payload.get("estado") or ""), quien):
            raise HTTPException(404, "No existe ese caso.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.get(API_ASISTENTE + "/brechas")
def api_asistente_brechas(request: Request):
    """El inventario (D5): cada brecha del catálogo con cuántos trámites la
    pidieron (sin los descartados), de qué sindicatos y cuándo fue el último.
    Una brecha que ya no está en el catálogo (se desarrolló) sale aparte."""
    _exigir_herramientas(request)
    casos = [c for c in db.casos_herramienta(HERRAMIENTA_ASISTENTE) if c.estado != "descartado"]
    conteo = {}
    for c in casos:
        r = _caso_asistente_resumen(c)
        for clave in r["brechas"]:
            x = conteo.setdefault(clave, {"casos": 0, "sindicatos": set(), "ultimo": "", "tramites": []})
            x["casos"] += 1
            if r["sindicato"]:
                x["sindicatos"].add(r["sindicato"])
            x["ultimo"] = max(x["ultimo"], c.creado or "")
            if len(x["tramites"]) < 6:
                x["tramites"].append({"id": c.id, "nombre": r["nombre"], "sindicato": r["sindicato"]})
    filas = []
    for clave, b in asistente_tramites.BRECHAS.items():
        x = conteo.get(clave, {"casos": 0, "sindicatos": set(), "ultimo": "", "tramites": []})
        filas.append({"clave": clave, "titulo": b["titulo"], "nivel": b["nivel"], "tam": b["tam"],
                      "backlog": b["backlog"], "recomendacion": b["rec"], "provisorio": b["hoy"],
                      "casos": x["casos"], "sindicatos": sorted(x["sindicatos"]), "ultimo": x["ultimo"],
                      "tramites": x["tramites"]})
    filas.sort(key=lambda f: (-f["casos"], f["nivel"], f["titulo"]))
    resueltas = [{"clave": k, "casos": v["casos"]} for k, v in conteo.items() if k not in asistente_tramites.BRECHAS]
    return {"brechas": filas, "resueltas": resueltas, "casos": len(casos)}


@app.get("/entornos/herramientas/asistente/casos.csv")
def entornos_asistente_casos_csv(request: Request):
    """Todos los casos, uno por brecha (más uno por caso sin brechas)."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    import csv
    import io
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    w.writerow(["caso", "creado", "quien", "estado", "sindicato", "tramite", "codigo", "brecha", "nivel", "nota"])
    for c in db.casos_herramienta(HERRAMIENTA_ASISTENTE):
        r = _caso_asistente_resumen(c)
        base = [c.id, c.creado, c.quien, c.estado, r["sindicato"], r["nombre"], r["codigo"]]
        filas = [[b["clave"], b["nivel"]] for b in (c.diferencias.get("brechas") or [])] or [["", ""]]
        for f in filas:
            w.writerow(base + f + [c.nota])
    contenido = "﻿" + salida.getvalue()
    return BinResponse(contenido.encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="casos-asistente-tramites-{fechas.hoy_texto()}.csv"'})


# ==================== Herramientas: Convenio y escalas ====================
# (2026-11-16, PLAN_CONVENIO_ESCALAS.md, bloques 3 y 4) La consulta de la
# grilla vigente del CCT 18/75 y el convenio en fichas, pintada como la app
# del afiliado (dos modelos de diseño) para validarla en /entornos antes de
# pasarla a /app. Es una CONSULTA, no un control: valores sueltos con su
# etiqueta, nunca un total. Los cálculos son de consulta_escalas.py y
# convenio_fichas.py (puros); acá solo van las puertas y el armado.
API_ESCALAS = "/api/entornos/herramientas/escalas"
ESCALAS_AFILIADO_PRUEBA = "27999999994"      # el afiliado de prueba de La Bancaria
ESCALAS_AGREGABLES = {"10": "titulo", "22": "caja"}   # artículos que alimentan la selección
ESCALAS_FICHA_CAMPOS = ("numero", "titulo", "capitulo", "antecedentes", "texto", "resumen",
                        "resumen_estado", "revisado_por", "revisado_en", "titulo_del_convenio",
                        "importe_titulo", "importe_nota")


def _escalas_sindicato_id():
    with db.get_session() as s:
        return s.exec(select(Sindicato.id).where(Sindicato.nombre.ilike("%Bancaria%"))
                      .order_by(Sindicato.id)).first()


def _escalas_actualizacion_pendiente():
    """La fecha ISO del comunicado más nuevo que la grilla vigente, o None
    (D9.6). Solo lee la base: al sitio lo consulta el proceso diario."""
    try:
        nuevo = db.estado_de_actualizacion().get("comunicado_nuevo")
        return (nuevo or {}).get("publicada") or None
    except Exception as e:
        print(f"[escalas] sin estado de actualización: {type(e).__name__}: {e}")
        return None


def _escalas_vigente(grillas: dict):
    return grillas[max(grillas)] if grillas else None


def _escalas_url_segura(url) -> str:
    """Solo se enlaza a https de labancaria.org (o un subdominio); otra cosa, vacío."""
    try:
        u = urlparse(url) if isinstance(url, str) else None
    except ValueError:
        return ""
    host = (u.hostname or "").lower() if u else ""
    ok = u and u.scheme == "https" and (host == "labancaria.org" or host.endswith(".labancaria.org"))
    return url if ok else ""


def _escalas_publicacion(periodo) -> dict:
    """Cuándo y dónde publicó el sindicato la grilla vigente del período (D5):
    fecha, nota y PDF de la fila publicada. Una lectura sola, ya cerrada (no
    se anida con ninguna otra sesión)."""
    vacio = {"publicada_sindicato": "", "fuente_nota": "", "fuente_pdf": ""}
    try:
        for f in db.listar_grillas(estados=("publicada",)):
            if f["periodo"] == periodo:
                fecha = f.get("publicada_sindicato") or ""
                return {"publicada_sindicato": fecha if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha) else "",
                        "fuente_nota": _escalas_url_segura(f.get("fuente_nota")),
                        "fuente_pdf": _escalas_url_segura(f.get("fuente_pdf"))}
    except Exception as e:
        print(f"[escalas] sin datos de publicación: {type(e).__name__}: {e}")
    return vacio


def _escalas_grilla_resumen(g: dict) -> dict:
    return {"periodo": g.get("periodo"), "nombre": g.get("nombre"),
            "firmada": g.get("firmada"),
            "fuentes": [u for u in (g.get("fuentes") or []) if _escalas_url_segura(u)],
            **_escalas_publicacion(g.get("periodo"))}


def _escalas_ficha(a: dict, grilla) -> dict:
    ficha = {k: a.get(k) for k in ESCALAS_FICHA_CAMPOS if k in a}
    ficha.setdefault("titulo_del_convenio", False)
    renglones = convenio_fichas.importe_vigente(a, grilla) if grilla else None
    ficha["valores_vigentes"] = ({
        "periodo": grilla.get("periodo"), "nombre": grilla.get("nombre"), "etiqueta": "publicado",
        "renglones": [{"rotulo": r["rotulo"], "importe": round(float(r["importe"]), 2),
                       "etiqueta": "publicado"} for r in renglones]} if renglones else None)
    ficha["agregable"] = ESCALAS_AGREGABLES.get(str(a["numero"]))
    return ficha


@app.get("/entornos/herramientas/convenio-escalas", response_class=HTMLResponse)
def entornos_convenio_escalas(request: Request, tema: str = "", paleta: str = ""):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    sid = _escalas_sindicato_id()
    marca = db.marca_sindicato(sid) if sid else {}
    apariencia = (db.apariencia_de(sid, ESCALAS_AFILIADO_PRUEBA) if sid
                  else {"tema": temas.TEMA_DEFECTO, "paleta": temas.PALETA_DEFECTO})
    # El selector de validación: cambia por la URL, no guarda nada en ninguna cuenta.
    apariencia = {**apariencia,
                  "tema": temas.tema_valido(tema) or apariencia["tema"],
                  "paleta": (temas.paleta_valida(paleta) or apariencia["paleta"]) if marca else "colm3na"}
    return templates.TemplateResponse("convenio_escalas.html", {
        "request": request,
        "sindicato": marca.get("nombre", "") if marca else "",
        "marca": marca or None,
        "marca_plataforma": db.marca_plataforma(),
        "apariencia": apariencia,
        "hay_marca": bool(marca),
        "modelos": [(k, v["nombre"]) for k, v in temas.TEMAS.items()],
        "api": API_ESCALAS,
    })


@app.get(f"{API_ESCALAS}/opciones")
def api_escalas_opciones(request: Request):
    _exigir_herramientas(request)
    return _escalas_responder_opciones(db.grillas_publicadas())


@app.post(f"{API_ESCALAS}/consulta")
async def api_escalas_consulta(request: Request):
    _exigir_herramientas(request)
    try:
        datos = await request.json()
    except Exception:
        raise HTTPException(400, "El pedido no es válido.")
    if not isinstance(datos, dict) or not isinstance(datos.get("seleccion"), dict):
        raise HTTPException(400, "Falta la selección.")
    periodo = datos.get("periodo")
    if periodo is not None and not isinstance(periodo, str):
        raise HTTPException(400, "El período no es válido.")
    grillas = await run_in_threadpool(db.grillas_publicadas)
    return await _escalas_responder_consulta(datos, periodo, grillas)


async def _escalas_responder_consulta(datos: dict, periodo, grillas: dict):
    """El cuerpo de `/consulta`, compartido con la de la app del afiliado."""
    try:
        res = consulta_escalas.consultar(datos["seleccion"], grillas, periodo)
        evo = consulta_escalas.evolucion(datos["seleccion"], grillas)
    except consulta_escalas.ConsultaInvalida as e:
        raise HTTPException(400, str(e))
    pub = await run_in_threadpool(_escalas_publicacion, res.get("periodo"))
    return {**res, "evolucion": evo, "publicacion": pub, "hoy": fechas.hoy_texto(),
            "actualizacion_pendiente": _escalas_actualizacion_pendiente()}


def _escalas_responder_opciones(grillas: dict):
    """El cuerpo de `/opciones`, compartido con la de la app del afiliado."""
    g = _escalas_vigente(grillas)
    if not g:
        return {"disponible": False, "mensaje": "Todavía no hay una grilla publicada."}
    return {"disponible": True, "grilla": _escalas_grilla_resumen(g),
            **consulta_escalas.opciones(g), "hoy": fechas.hoy_texto(),
            "actualizacion_pendiente": _escalas_actualizacion_pendiente()}


@app.get(f"{API_ESCALAS}/convenio")
def api_escalas_convenio(request: Request):
    _exigir_herramientas(request)
    conv = convenio_fichas.cargar()
    g = _escalas_vigente(db.grillas_publicadas())
    return {
        "convenio": {k: conv.get(k) for k in ("id", "nombre", "descripcion", "sindicato", "fuente", "nota", "leido")},
        "grilla": {"periodo": g.get("periodo"), "nombre": g.get("nombre")} if g else None,
        "grupos": convenio_fichas.indice(),
        "situaciones": [{"id": s["id"], "titulo": s["titulo"], "nota": s.get("nota", ""),
                         "articulos": list(s["articulos"])} for s in conv["situaciones"]],
        "articulos": [_escalas_ficha(a, g) for a in list(conv["articulos"]) + list(conv.get("transitorias", []))],
        "cantidad_articulos": len(conv["articulos"]),
    }


@app.get(API_ESCALAS + "/convenio/articulo/{numero}")
def api_escalas_articulo(numero: str, request: Request):
    _exigir_herramientas(request)
    a = convenio_fichas.articulo(numero)
    if not a:
        raise HTTPException(404, "Ese artículo no existe en el convenio.")
    return _escalas_ficha(a, _escalas_vigente(db.grillas_publicadas()))


# ---- Pase a la app del afiliado (D42 a D48): grilla y texto del convenio ----
# Misma consulta que la herramienta, pero con la sesión del trabajador, el
# módulo `grilla_convenio` y el convenio que plataforma asignó al sindicato.
# El sindicato sale de la sesión. La herramienta de /entornos queda como está.
API_GRILLA_APP = "/api/app/grilla"


def _exigir_grilla_app(request: Request) -> str:
    """Sesión de afiliado (401), módulo `grilla_convenio` (403) y convenio
    asignado y existente (404). Devuelve el id del convenio del sindicato."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(401, "Sin sesión")
    sid = _sindicato_activo_trabajador(request, cuil)
    if not sid:
        raise HTTPException(403, "Elegí tu sindicato")
    _exigir_modulo(sid, "grilla_convenio")
    convenio = db.convenio_grilla_de(sid)
    if not convenio_fichas.existe(convenio):
        raise HTTPException(404, "Tu sindicato no tiene un convenio cargado.")
    return convenio


@app.get(f"{API_GRILLA_APP}/opciones")
def api_grilla_app_opciones(request: Request):
    convenio = _exigir_grilla_app(request)
    return _escalas_responder_opciones(db.grillas_publicadas(convenio))


@app.post(f"{API_GRILLA_APP}/consulta")
async def api_grilla_app_consulta(request: Request):
    convenio = _exigir_grilla_app(request)
    try:
        datos = await request.json()
    except Exception:
        raise HTTPException(400, "El pedido no es válido.")
    if not isinstance(datos, dict) or not isinstance(datos.get("seleccion"), dict):
        raise HTTPException(400, "Falta la selección.")
    periodo = datos.get("periodo")
    if periodo is not None and not isinstance(periodo, str):
        raise HTTPException(400, "El período no es válido.")
    grillas = await run_in_threadpool(db.grillas_publicadas, convenio)
    return await _escalas_responder_consulta(datos, periodo, grillas)


def _grilla_app_texto(a: dict) -> dict:
    return {"numero": a.get("numero"), "titulo": a.get("titulo") or "", "texto": a.get("texto") or ""}


@app.get(f"{API_GRILLA_APP}/convenio")
def api_grilla_app_convenio(request: Request):
    """El texto literal del convenio agrupado por sección, y nada más: sin
    resúmenes, notas, situaciones ni estados de revisión (D46)."""
    convenio = _exigir_grilla_app(request)
    conv = convenio_fichas.cargar(convenio)
    por_numero = {str(a["numero"]).upper(): a for a in conv["articulos"]}
    transitorias = {str(a["numero"]).upper(): a for a in conv.get("transitorias", [])}
    usados: set = set()
    secciones = []
    for g in conv.get("grupos", []):
        arts = []
        for n in g.get("articulos", []):
            clave = str(n).upper()
            usados.add(clave)
            if clave in por_numero:
                arts.append(_grilla_app_texto(por_numero[clave]))
        if arts:
            secciones.append({"id": g["id"], "titulo": g["titulo"], "articulos": arts})
    # Un artículo que ningún grupo nombra no se pierde: va en una sección final.
    sueltos = [_grilla_app_texto(a) for a in conv["articulos"] if str(a["numero"]).upper() not in usados]
    if sueltos:
        secciones.append({"id": "otros", "titulo": "Otros artículos", "articulos": sueltos})
    return {
        "convenio": {"nombre": conv.get("nombre") or "", "descripcion": conv.get("descripcion") or ""},
        "secciones": secciones,
        "transitorias": [_grilla_app_texto(a) for a in conv.get("transitorias", [])],
        "cierre": conv.get("cierre") or "",
        "pdf": f"{API_GRILLA_APP}/convenio.pdf",
    }


@app.get(f"{API_GRILLA_APP}/convenio.pdf")
def api_grilla_app_convenio_pdf(request: Request):
    convenio = _exigir_grilla_app(request)
    # El nombre del archivo sale del id, ya validado contra el catálogo.
    ruta = convenio_fichas.CARPETA / f"{convenio}.pdf"
    if ruta.resolve().parent != convenio_fichas.CARPETA.resolve() or not ruta.is_file():
        raise HTTPException(404, "El convenio no está disponible para descargar.")
    return BinResponse(
        ruta.read_bytes(), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="convenio-{convenio}.pdf"',
                 "Cache-Control": "private, max-age=3600",
                 "X-Content-Type-Options": "nosniff"})


# ---- Convenio, segunda versión (D31 a D37): preguntas frecuentes y consulta con IA ----
# Tope de preguntas a la IA por IP y por hora. En memoria del proceso (como los
# demás frenos): con varios workers es por proceso. La IP solo sirve para contar,
# nunca se guarda ni va a PreguntaConvenio.
CONVENIO_IA_TOPE_DEFECTO = 30
CONVENIO_IA_VENTANA_S = 3600
_preguntas_ia_por_ip: dict[str, list] = {}
_preguntas_ia_global: list = []
CONVENIO_IA_FACTOR_GLOBAL = 10      # el proceso entero acepta, por hora, 10 veces el tope de una IP


def _convenio_ia_tope() -> int:
    try:
        return max(1, int(os.getenv("CONVENIO_IA_TOPE", CONVENIO_IA_TOPE_DEFECTO)))
    except ValueError:
        return CONVENIO_IA_TOPE_DEFECTO


def _convenio_ia_pasa_el_tope(ip: str) -> bool:
    """Cuenta esta pregunta; True si la IP ya se pasó del tope en la última hora."""
    import time
    ahora = time.time()
    # Tope GLOBAL del proceso: X-Forwarded-For lo escribe quien llama, así que
    # inventar una IP por pedido saltea el tope por IP (y llenar la tabla la vacía).
    # Esto no se puede esquivar cambiando de IP.
    _preguntas_ia_global[:] = [t for t in _preguntas_ia_global if ahora - t < CONVENIO_IA_VENTANA_S]
    if len(_preguntas_ia_global) >= _convenio_ia_tope() * CONVENIO_IA_FACTOR_GLOBAL:
        return True
    _preguntas_ia_global.append(ahora)
    marcas = [t for t in _preguntas_ia_por_ip.get(ip, []) if ahora - t < CONVENIO_IA_VENTANA_S]
    if len(marcas) >= _convenio_ia_tope():
        _preguntas_ia_por_ip[ip] = marcas
        return True
    marcas.append(ahora)
    _preguntas_ia_por_ip[ip] = marcas
    if len(_preguntas_ia_por_ip) > 5000:        # que la tabla no crezca sin límite
        _preguntas_ia_por_ip.clear()
        _preguntas_ia_por_ip[ip] = marcas
    return False


# ---- Preguntas frecuentes en la base (D41): sembrado, refresco por sello y curado ----
_FAQ_SELLO = {"sello": None}
_FAQ_LOCK = threading.Lock()


def _refrescar_preguntas(forzar: bool = False) -> None:
    """Deja `convenio_faq` con las preguntas vigentes de la base (todas menos las
    retiradas). Con `forzar` siembra desde data/ si el convenio no tiene ninguna.
    Si no, mira el sello (una consulta barata) en CADA llamada: con varios workers
    un cambio hecho en uno se ve en los otros en el pedido siguiente. Si la base
    no responde deja lo que ya había (el archivo o lo último registrado)."""
    with _FAQ_LOCK:
        if forzar:
            db.sembrar_preguntas()
        sello = db.sello_preguntas()
        if sello.startswith("0:"):            # tabla vacía (base nueva o recién migrada): se siembra
            db.sembrar_preguntas()
            sello = db.sello_preguntas()
        if forzar or sello != _FAQ_SELLO["sello"]:
            convenio_faq.registrar(db.CONVENIO_BANCARIO, db.datos_preguntas_vigentes())
            _FAQ_SELLO["sello"] = sello


def _preguntas_al_dia() -> None:
    try:
        _refrescar_preguntas()
    except Exception as e:
        print(f"[frecuentes] no se pudo refrescar ({type(e).__name__}: {e})")


@app.get(API_ESCALAS + "/frecuentes")
def api_escalas_frecuentes(request: Request):
    _exigir_herramientas(request)
    _preguntas_al_dia()
    return convenio_faq.publico()


@app.get(API_ESCALAS + "/frecuentes/curado")
def api_escalas_frecuentes_curado(request: Request):
    """Alias de la vista vieja del equipo (solo lo vigente); la pantalla de curado usa /curado."""
    _exigir_herramientas(request)
    _preguntas_al_dia()
    return convenio_faq.curado()


# ---- Curado de las preguntas frecuentes (D41) ----
CURADO = API_ESCALAS + "/curado"


def _curado_rechazo(errores: list, estado: int = 400) -> JSONResponse:
    resumen = "; ".join((f"{e['campo']}: {e['mensaje']}" if e.get("campo") else e["mensaje"]) for e in errores[:6])
    return JSONResponse({"detail": resumen or "Pedido inválido.", "errores": errores}, status_code=estado)


def _curado_clave(clave: str) -> str:
    if not isinstance(clave, str) or len(clave) > convenio_faq.MAX["id"] or not convenio_faq.SLUG.match(clave):
        raise HTTPException(404, "No existe esa pregunta.")
    return clave


def _curado_conflicto(clave: str) -> JSONResponse:
    return JSONResponse({"detail": "Otra persona cambió esta pregunta mientras la editabas. No se guardó nada.",
                         "errores": [{"campo": "", "codigo": "conflicto",
                                      "mensaje": "Otra persona cambió esta pregunta mientras la editabas. "
                                                 "No se guardó nada para no pisar su trabajo: traé la última versión y volvé a hacer tu cambio."}]},
                        status_code=409)


def _curado_version(cuerpo: dict):
    """(version | None, errores): la versión que la persona tenía abierta (opcional)."""
    v = cuerpo.get("version")
    if v is None:
        return None, []
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10**9:
        return None, [{"campo": "version", "mensaje": "tiene que ser el número de versión que trajo la pregunta"}]
    return v, []


_CAMPOS_VISIBLES = ("pregunta", "en_corto", "respuesta", "segun_ley", "por_banco")


def _curado_validar(dato: dict, parcial: bool = False):
    """`convenio_faq.validar_pregunta` más lo que la IA exige de cualquier texto que repita
    (sin enlaces, correos ni marcas de formato). Una retirada (parcial) solo pasa la primera."""
    limpio, errores = convenio_faq.validar_pregunta(dato, parcial=parcial)
    if not parcial and not errores:
        for k in _CAMPOS_VISIBLES:
            motivo = consulta_convenio_ia.forma_no_repetible(limpio.get(k) or "")
            if motivo:
                errores.append({"campo": k, "mensaje": motivo})
    return limpio, errores


def _curado_cupo(filas: list, clave: str, resultante: dict, vigente: bool, nueva: bool = False) -> list:
    """Errores si el cambio hace que las preguntas vigentes ya no entren en el prompt de la IA
    (o que haya demasiadas filas). Un cambio que no agranda el total nunca se rechaza."""
    if nueva and len(filas) >= convenio_faq.TOPE_PREGUNTAS:
        return [{"campo": "", "mensaje": f"Ya hay {len(filas)} preguntas, el máximo. Retirá o juntá algunas antes de crear otra."}]
    antes = sum(convenio_faq.peso_prompt(f) for f in filas if f["estado"] != "retirada")
    propia = next((f for f in filas if f["id"] == clave), None)
    despues = antes - (convenio_faq.peso_prompt(propia) if propia and propia["estado"] != "retirada" else 0)
    despues += convenio_faq.peso_prompt(resultante) if vigente else 0
    if despues > convenio_faq.TOPE_PROMPT_CARACTERES and despues > antes:
        return [{"campo": "", "mensaje": "Entre todas las preguntas publicadas ya hay demasiado texto para que la consulta con IA las lea "
                                          f"({despues:,} caracteres; el máximo es {convenio_faq.TOPE_PROMPT_CARACTERES:,}). "
                                          "Acortá esta pregunta o retirá otras.".replace(",", ".")}]
    return []


def _curado_listado(**filtros) -> list:
    orden_tema = {t["clave"]: i for i, t in enumerate(convenio_faq.temas_catalogo())}
    filas = db.listar_preguntas(db.CONVENIO_BANCARIO, **filtros)
    return sorted(filas, key=lambda f: (orden_tema.get(f["tema"], 999), f["orden"], f["id"]))


@app.get(CURADO)
def api_curado(request: Request, estado: str = Query("", max_length=20), tema: str = Query("", max_length=60),
               q: str = Query("", max_length=200)):
    _exigir_herramientas(request)
    if estado and estado not in db.ESTADOS_FAQ:
        return _curado_rechazo([{"campo": "estado", "mensaje": "tiene que ser sin_revisar, revisada o retirada"}])
    todas = db.listar_preguntas(db.CONVENIO_BANCARIO)
    conteos = {e: sum(1 for f in todas if f["estado"] == e) for e in db.ESTADOS_FAQ}
    conteos["total"] = len(todas)
    preguntas = _curado_listado(estado=estado, tema=tema, q=q.strip()) if (estado or tema or q.strip()) \
        else _curado_listado()
    return {"temas": convenio_faq.temas_catalogo(), "conteos": conteos, "preguntas": preguntas}


@app.get(CURADO + "/articulos")
def api_curado_articulos(request: Request):
    _exigir_herramientas(request)
    conv = convenio_fichas.cargar()
    return [{"numero": a["numero"], "titulo": a["titulo"]}
            for a in list(conv["articulos"]) + list(conv.get("transitorias", []))]


@app.post(CURADO + "/reordenar")
def api_curado_reordenar(request: Request, payload: Any = Body(default=None)):
    quien = _exigir_herramientas(request)
    if not isinstance(payload, dict):
        return _curado_rechazo([{"campo": "", "mensaje": "el cuerpo tiene que ser un objeto JSON"}])
    tema, claves = payload.get("tema"), payload.get("claves")
    if not isinstance(tema, str) or tema not in {t["clave"] for t in convenio_faq.temas_catalogo()}:
        return _curado_rechazo([{"campo": "tema", "mensaje": "el tema no existe"}])
    if not isinstance(claves, list) or len(claves) > 500 or any(not isinstance(c, str) for c in claves):
        return _curado_rechazo([{"campo": "claves", "mensaje": "tiene que ser la lista de ids del tema"}])
    try:
        filas = db.reordenar_preguntas(db.CONVENIO_BANCARIO, tema, claves, quien)
    except ValueError as e:
        return _curado_rechazo([{"campo": "claves", "mensaje": str(e)}])
    _preguntas_al_dia()
    return {"ok": True, "preguntas": filas}


@app.post(CURADO)
def api_curado_crear(request: Request, payload: Any = Body(default=None)):
    quien = _exigir_herramientas(request)
    limpio, errores = _curado_validar(payload)
    if not errores:
        errores = _curado_cupo(db.listar_preguntas(db.CONVENIO_BANCARIO), limpio["id"], limpio, True, nueva=True)
    if errores:
        return _curado_rechazo(errores)
    try:
        f = db.crear_pregunta(db.CONVENIO_BANCARIO, limpio, quien)
    except ValueError as e:
        return _curado_rechazo([{"campo": "id", "mensaje": str(e)}], 409)
    _preguntas_al_dia()
    return {"ok": True, "pregunta": f}


@app.get(CURADO + "/{clave}")
def api_curado_una(request: Request, clave: str):
    _exigir_herramientas(request)
    _curado_clave(clave)
    f = db.obtener_pregunta(clave)
    if f is None:
        raise HTTPException(404, "No existe esa pregunta.")
    return {"pregunta": f, "historial": db.historial_pregunta(clave, limite=20)}


def _curado_motivo(cuerpo: dict) -> tuple:
    """(motivo, detalle, errores) del cuerpo de un cambio de estado."""
    errores: list = []
    motivo = convenio_faq._t({"motivo_retiro": cuerpo.get("motivo")}, "motivo_retiro", errores)
    detalle = convenio_faq._t({"detalle_retiro": cuerpo.get("detalle")}, "detalle_retiro", errores)
    for e in errores:
        e["campo"] = "motivo" if e["campo"] == "motivo_retiro" else "detalle"
    return motivo, detalle, errores


def _curado_estado_pedido(cuerpo: dict):
    """El estado pedido: (estado, errores)."""
    e = cuerpo.get("estado")
    if not isinstance(e, str) or e not in db.ESTADOS_FAQ:
        return "", [{"campo": "estado", "mensaje": "tiene que ser sin_revisar, revisada o retirada"}]
    return e, []


@app.post(CURADO + "/{clave}/estado")
def api_curado_estado(request: Request, clave: str, payload: Any = Body(default=None)):
    quien = _exigir_herramientas(request)
    _curado_clave(clave)
    if not isinstance(payload, dict):
        return _curado_rechazo([{"campo": "", "mensaje": "el cuerpo tiene que ser un objeto JSON"}])
    estado, errores = _curado_estado_pedido(payload)
    motivo, detalle, e2 = _curado_motivo(payload)
    version, e3 = _curado_version(payload)
    if errores or e2 or e3:
        return _curado_rechazo(errores + e2 + e3)
    actual = db.obtener_pregunta(clave)
    if actual is None:
        raise HTTPException(404, "No existe esa pregunta.")
    if estado != "retirada" and actual["estado"] == "retirada" or estado == "revisada":
        # Para mostrarla (o darla por revisada) tiene que cumplir todas las reglas.
        _, errores = _curado_validar(actual)
        if not errores and actual["estado"] == "retirada":
            errores = _curado_cupo(db.listar_preguntas(db.CONVENIO_BANCARIO), clave, actual, True)
        if errores:
            return _curado_rechazo(errores)
    try:
        f = db.cambiar_estado_pregunta(db.CONVENIO_BANCARIO, clave, estado, quien, motivo, detalle, version)
    except db.ConflictoPregunta:
        return _curado_conflicto(clave)
    except ValueError as e:
        return _curado_rechazo([{"campo": "motivo" if estado == "retirada" else "estado", "mensaje": str(e)}])
    _preguntas_al_dia()
    return {"ok": True, "pregunta": f}


@app.post(CURADO + "/{clave}/eliminar")
def api_curado_eliminar(request: Request, clave: str, payload: Any = Body(default=None)):
    """D48: elimina la pregunta (estado `eliminada`, queda el registro del cambio). Con `version`,
    409 si otra persona la cambió. Una ya eliminada o inexistente es 404."""
    quien = _exigir_herramientas(request)
    _curado_clave(clave)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return _curado_rechazo([{"campo": "", "mensaje": "el cuerpo tiene que ser un objeto JSON"}])
    version, errores = _curado_version(payload)
    if errores:
        return _curado_rechazo(errores)
    try:
        f = db.eliminar_pregunta(db.CONVENIO_BANCARIO, clave, quien, version)
    except db.ConflictoPregunta:
        return _curado_conflicto(clave)
    if f is None:
        raise HTTPException(404, "No existe esa pregunta.")
    _preguntas_al_dia()
    return {"ok": True, "pregunta": f}


@app.post(CURADO + "/{clave}")
def api_curado_editar(request: Request, clave: str, payload: Any = Body(default=None)):
    quien = _exigir_herramientas(request)
    _curado_clave(clave)
    if not isinstance(payload, dict):
        return _curado_rechazo([{"campo": "", "mensaje": "el cuerpo tiene que ser un objeto JSON"}])
    actual = db.obtener_pregunta(clave)
    if actual is None:
        raise HTTPException(404, "No existe esa pregunta.")
    if "id" in payload and payload["id"] != clave:
        return _curado_rechazo([{"campo": "id", "mensaje": "el id no se puede cambiar"}])
    estado, motivo, detalle, errores = "", "", "", []
    if payload.get("estado") is not None:
        estado, errores = _curado_estado_pedido(payload)
        motivo, detalle, e2 = _curado_motivo(payload)
        errores += e2
    version, e3 = _curado_version(payload)
    errores += e3
    if errores:
        return _curado_rechazo(errores)
    unido = {k: actual[k] for k in (*db.CONTENIDO_FAQ, "id")}
    unido.update({k: payload[k] for k in db.CONTENIDO_FAQ if k in payload})
    resultante = estado or actual["estado"]
    limpio, errores = _curado_validar(unido, parcial=resultante == "retirada")
    if not errores:
        errores = _curado_cupo(db.listar_preguntas(db.CONVENIO_BANCARIO), clave, limpio, resultante != "retirada")
    if errores:
        return _curado_rechazo(errores)
    try:
        f = db.editar_pregunta(db.CONVENIO_BANCARIO, clave, limpio, quien, estado, motivo, detalle, version)
    except db.ConflictoPregunta:
        return _curado_conflicto(clave)
    except ValueError as e:
        return _curado_rechazo([{"campo": "motivo" if estado == "retirada" else "estado", "mensaje": str(e)}])
    if f is None:
        raise HTTPException(404, "No existe esa pregunta.")
    _preguntas_al_dia()
    return {"ok": True, "pregunta": f}


@app.post(API_ESCALAS + "/preguntar")
def api_escalas_preguntar(request: Request, payload: dict = Body(default={})):
    """Una pregunta a la IA, sin historial. La IA corre SIN sesión de base abierta;
    el registro (UsoIA y PreguntaConvenio) se hace después, cada uno con la suya."""
    _exigir_herramientas(request)
    try:
        pregunta = consulta_convenio_ia.normalizar_pregunta(payload.get("pregunta") if isinstance(payload, dict) else None)
    except consulta_convenio_ia.PreguntaInvalida as e:
        raise HTTPException(400, str(e))
    if _convenio_ia_pasa_el_tope(_ip_de(request)):
        raise HTTPException(429, "Hiciste muchas preguntas seguidas. Probá de nuevo en un rato.")
    _preguntas_al_dia()
    r = consulta_convenio_ia.consultar(pregunta)
    uso = r.get("uso")
    if uso:
        try:
            db.registrar_uso_ia(None, "", "herramienta", uso["modelo"], uso["tokens_entrada"], uso["tokens_salida"],
                                uso.get("duracion_ms", 0), uso.get("tokens_cache_lectura", 0),
                                uso.get("tokens_cache_escritura", 0))
        except Exception as e:
            print(f"[convenio-ia] no se registró el uso de IA: {type(e).__name__}: {e}")
    consulta_id = db.guardar_pregunta_convenio(pregunta, r["resultado"], r["motivo"], r["articulos"], r["frecuentes"],
                                               r["respuesta"], r["modelo"])
    arts, frec = consulta_convenio_ia.referencias(r["articulos"], r["frecuentes"])
    return {"responde": r["resultado"] == "respondida", "respuesta": r["respuesta"], "articulos": arts,
            "frecuentes": frec, "consulta_id": consulta_id, "puede_enviar": r["resultado"] != "respondida"}


@app.post(API_ESCALAS + "/consultas/{consulta_id}/enviar")
def api_escalas_consulta_enviar(request: Request, consulta_id: IdEscalas):
    _exigir_herramientas(request)
    if not db.enviar_pregunta_convenio(consulta_id):
        raise HTTPException(404, "Esa consulta no existe.")
    return {"ok": True, "consulta_id": consulta_id, "enviada": True}


@app.get(API_ESCALAS + "/consultas")
def api_escalas_consultas(request: Request):
    _exigir_herramientas(request)
    return db.preguntas_convenio()


# ==================== Herramientas: Laboratorio de modelos ====================
# (2026-10-29, pedido de SDN) El banco de pruebas de /plataforma, replicado
# como herramienta AISLADA de /entornos y abierto a otros proveedores (Kimi
# de Moonshot, Qwen de Alibaba...): el mismo archivo leído por varios modelos,
# lado a lado, con tiempo y costo, y cada corrida guardada como ensayo para
# comparar después con números. Motor en laboratorio_modelos.py; ninguna ruta
# de la app real lo importa. Las lecturas de Anthropic SÍ se registran en
# UsoIA como «prueba» (son gasto real de la misma clave); las de los otros
# proveedores quedan solo en el ensayo: UsoIA es el consumo de Anthropic.
HERRAMIENTA_LABORATORIO = laboratorio_modelos.HERRAMIENTA
API_LABORATORIO = "/api/entornos/herramientas/laboratorio"
# Lo que se espera a UN modelo, como máximo: pasado eso, el ensayo sigue con los
# que contestaron y ese queda como "no terminó". Un modelo que no vuelve no
# puede dejar sin resultado a los otros cuatro (SDN, 2026-10-29).
LABORATORIO_LIMITE_S = laboratorio_modelos.TIEMPO_MAXIMO_S
# Corridas en curso: id → claves que la pantalla pidió detener ("*" = todas).
# En memoria del proceso: Pruebas corre un worker, y es una herramienta de
# evaluación; con varios workers el pedido de detener podría caer en otro.
_CORRIDAS_LABORATORIO: dict = {}


def _nuevo_rid() -> str:
    return uuid.uuid4().hex[:12]


@app.get("/entornos/herramientas/laboratorio-modelos", response_class=HTMLResponse)
def entornos_laboratorio_modelos(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("laboratorio_modelos.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "estados": db.ESTADOS_CASO, "api": API_LABORATORIO,
    })


def _modelo_produccion_laboratorio() -> str:
    """Clave `anthropic:<modelo>` del modelo que hoy lee recibos en la app
    (`db.modelo_ia("recibos")`, elegible desde /plataforma)."""
    return laboratorio_modelos.clave(laboratorio_modelos.ANTHROPIC, db.modelo_ia("recibos"))


@app.get(API_LABORATORIO + "/catalogo")
def api_laboratorio_catalogo(request: Request):
    """Proveedores y modelos con qué variable falta en este entorno, más dos
    avisos que cambian cómo leer los resultados: si el extractor está
    simulado (MOCK_EXTRACTOR=1: las lecturas de Claude no son reales) y si
    el enmascarado está disponible para tapar antes de mandar."""
    _exigir_herramientas(request)
    laboratorio_modelos.configurar_claves(db.claves_laboratorio())
    return {**laboratorio_modelos.catalogo_pantalla(),
            # El modelo que HOY lee los recibos en la app: el que eligió
            # plataforma en Uso de IA → Modelos (vacío = el default del
            # extractor). Es la referencia natural del laboratorio.
            "produccion": _modelo_produccion_laboratorio(),
            "mock": os.getenv("MOCK_EXTRACTOR") == "1",
            "enmascarado": preparacion.modo() != "apagado",
            "resumen": laboratorio_modelos.resumen_por_modelo(
                [{"real": c.real, "estado": c.estado} for c in db.casos_herramienta(HERRAMIENTA_LABORATORIO)])}


@app.post(API_LABORATORIO + "/claves")
def api_laboratorio_clave(request: Request, payload: dict = Body(...)):
    """Pega (o borra, con clave vacía) la clave de un proveedor desde la
    pantalla, sin pasar por Render. Solo los proveedores del catálogo que no
    son Anthropic; si la variable existe en el entorno, manda esa. Nunca
    vuelve la clave entera: solo la pista. Como escribe credenciales, exige
    un usuario nominal de plataforma (el pase de la landing no alcanza) y deja
    registrado quién tocó qué proveedor, sin el valor."""
    _exigir_herramientas(request)
    sesion = sesion_actual(request, "plataforma")
    if not sesion or not sesion.get("ident"):
        raise HTTPException(403, "Guardar claves requiere ingresar como usuario de plataforma.")
    prov = laboratorio_modelos.proveedor(str(payload.get("proveedor") or ""))
    if prov is None or prov["id"] == laboratorio_modelos.ANTHROPIC:
        raise HTTPException(422, "Ese proveedor no admite clave desde acá.")
    clave = str(payload.get("clave") or "").strip()
    if clave and (len(clave) < 8 or any(c.isspace() for c in clave)):
        raise HTTPException(422, "Eso no parece una clave: muy corta o con espacios.")
    db.set_clave_laboratorio(prov["variable"], clave)
    db.registrar_log_plataforma("laboratorio_clave", sesion["ident"], objetivo=prov["id"],
                                ip=_ip_de(request), detalle="guardada" if clave else "quitada")
    laboratorio_modelos.configurar_claves(db.claves_laboratorio())
    return {"ok": True, "configurado": laboratorio_modelos.configurado(prov),
            "origen": laboratorio_modelos.origen_clave(prov),
            "pista": laboratorio_modelos.pista(laboratorio_modelos.clave_de(prov)) if clave else ""}


async def _laboratorio_correr(request: Request, archivo: UploadFile, tipo: str, modelos: list,
                              tapar: str, nota: str):
    """El núcleo del ensayo, como generador de eventos: `inicio` (qué modelos
    van), un `modelo` por cada uno que termina (en el orden en que terminan,
    para el progreso en vivo) y `fin` con el resultado entero. `/correr` lo
    consume y devuelve solo el final; `/correr-en-vivo` lo transmite.

    Lee el archivo con cada modelo elegido, en paralelo, y guarda el ensayo.
    Mismo esquema que /plataforma/probar-modelos: el archivo se prepara UNA
    vez y las N llamadas comparten la imagen; un modelo que falla vuelve con
    su error al lado de los que contestaron.

    `tapar`: manda a TODOS los modelos la versión con los datos personales
    cubiertos (preparacion.py, como la app en Pruebas) y rearma la identidad
    del lado nuestro. Es la opción por defecto en la pantalla cuando el
    enmascarado está disponible: un recibo real que sale hacia un proveedor
    nuevo es justo donde más vale tapar (Ley 25.326)."""
    quien = _exigir_herramientas(request)
    laboratorio_modelos.configurar_claves(db.claves_laboratorio())
    if tipo not in laboratorio_modelos.TIPOS:
        raise HTTPException(422, "Tipo de archivo desconocido.")
    elegidos = []
    # El de producción va primero si está elegido: la referencia es el primero
    # que contesta, y lo que interesa medir es quién se aparta del que hoy usa
    # la app, no del que quedó primero en la lista (SDN, 2026-10-29).
    produccion = _modelo_produccion_laboratorio()
    for clave in sorted(dict.fromkeys(modelos), key=lambda c: c != produccion):
        m = laboratorio_modelos.modelo(clave)
        if m is None:
            raise HTTPException(422, f"{clave} no está en el catálogo del laboratorio.")
        if not m["configurado"]:
            raise HTTPException(422, f"{m['nombre']}: falta la variable {m['variable']} en este entorno.")
        elegidos.append(clave)
    if not elegidos:
        raise HTTPException(422, "Elegí al menos un modelo.")
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(422, "El archivo llegó vacío.")
    if len(contenido) > LEER_MAX_BYTES:
        raise HTTPException(422, "El archivo pasa de 10 MB.")
    try:
        imagen = await run_in_threadpool(preparar_imagen, contenido, archivo.content_type)
    except imagenes.FormatoNoAdmitido:
        raise ErrorApp("E-IMAGEN-02")
    except Exception as e:
        print(f"[laboratorio] no se pudo preparar el archivo: {type(e).__name__}: {e}")
        raise HTTPException(422, "No se pudo abrir el archivo. ¿Es una imagen o un PDF?")

    prep, enmascarado = None, None
    if tapar and preparacion.modo() != "apagado":
        prep = await run_in_threadpool(preparacion.preparar, contenido, archivo.content_type, None, "activo")
        rid = db.registrar_enmascarado(None, "prueba", prep.registro)
        await _guardar_diagnostico(rid, prep, contenido, archivo.content_type)
        r = prep.registro
        enmascarado = {"tapado": prep.tapado, "camino": r.get("camino"), "motivo": r.get("motivo"),
                       "cajas": r.get("cajas"), "fugas": r.get("fugas"), "total_ms": r.get("total_ms")}
    tapado = bool(prep is not None and prep.tapado)
    img = prep.imagen if tapado else imagen
    rid = _nuevo_rid()
    _CORRIDAS_LABORATORIO.setdefault(rid, set())
    yield {"evento": "inicio", "corrida": rid, "limite_s": LABORATORIO_LIMITE_S,
           "modelos": [{"clave": c, "nombre": laboratorio_modelos.modelo(c)["nombre"]} for c in elegidos],
           "tapado": tapado}

    async def uno(clave):
        try:
            return clave, await run_in_threadpool(laboratorio_modelos.leer, clave, tipo, contenido,
                                                  archivo.content_type, img, tapado)
        except Exception as e:  # noqa: BLE001 -- el error es el dato de esa fila
            return clave, e

    def evento_de(clave, r):
        m = laboratorio_modelos.modelo(clave)
        if isinstance(r, BaseException):
            return {"evento": "modelo", "clave": clave, "ok": False, "error": laboratorio_modelos._etiqueta_error(r)}
        uso = r[1]
        return {"evento": "modelo", "clave": clave, "ok": True,
                "duracion_txt": precios_ia.segundos(uso.get("duracion_ms", 0)),
                "costo_txt": precios_ia.usd(laboratorio_modelos.costo_de(m, uso["tokens_entrada"], uso["tokens_salida"]))}

    por_clave = {}
    pendientes = {asyncio.ensure_future(uno(c)): c for c in elegidos}
    arranque = asyncio.get_event_loop().time()
    try:
        while pendientes:
            hechas, _ = await asyncio.wait(list(pendientes), timeout=0.5, return_when=asyncio.FIRST_COMPLETED)
            for t in hechas:
                clave, r = t.result()
                pendientes.pop(t)
                por_clave[clave] = r
                yield evento_de(clave, r)
            # Lo que la pantalla pidió detener, y lo que se pasó del tope: se deja
            # de esperar (el hilo sigue solo hasta que la API conteste, pero su
            # resultado se descarta) y el ensayo sigue con los demás.
            detener = _CORRIDAS_LABORATORIO.get(rid, set())
            pasado = asyncio.get_event_loop().time() - arranque > LABORATORIO_LIMITE_S
            for t, clave in list(pendientes.items()):
                if clave in detener or "*" in detener:
                    motivo = "detenido desde la pantalla"
                elif pasado:
                    motivo = f"no terminó en {LABORATORIO_LIMITE_S} s: el laboratorio no espera más"
                else:
                    continue
                pendientes.pop(t)
                t.cancel()
                por_clave[clave] = laboratorio_modelos.ErrorProveedor(motivo)
                yield evento_de(clave, por_clave[clave])
    finally:
        _CORRIDAS_LABORATORIO.pop(rid, None)
    lecturas = [por_clave[c] for c in elegidos]

    for clave, r in zip(elegidos, lecturas):
        m = laboratorio_modelos.modelo(clave)
        es_anthropic = m["proveedor"] == laboratorio_modelos.ANTHROPIC
        if isinstance(r, BaseException):
            print(f"[laboratorio] {clave}: {type(r).__name__}: {r}")
            if es_anthropic:
                _registrar_uso_fallido(r, None, "", "prueba")
            continue
        datos, uso = r
        if es_anthropic:
            db.registrar_uso_ia(None, "", "prueba", uso["modelo"], uso["tokens_entrada"],
                                uso["tokens_salida"], uso.get("duracion_ms", 0),
                        uso.get("tokens_cache_lectura", 0), uso.get("tokens_cache_escritura", 0))
        if tapado:
            if tipo == "aportes":
                preparacion.rearmar_aportes(datos, prep.analisis, None)
            else:
                preparacion.rearmar_recibo(datos, prep.analisis, None)
    resultado = laboratorio_modelos.armar_resultado(tipo, elegidos, lecturas)
    nota = str(nota or "").strip()[:4000]
    caso_id = db.guardar_caso_herramienta(
        herramienta=HERRAMIENTA_LABORATORIO, quien=quien, grilla=tipo,
        banco=(archivo.filename or "")[:120], nota=nota,
        entrada={"tipo": tipo, "archivo": archivo.filename or "", "bytes": len(contenido),
                 "imagen_bytes": laboratorio_modelos.tamanio_imagen(img), "modelos": elegidos,
                 "tapado": tapado, "enmascarado": enmascarado, "mock": os.getenv("MOCK_EXTRACTOR") == "1"},
        esperado={}, real=laboratorio_modelos.para_guardar(tipo, elegidos, lecturas, resultado),
        diferencias={"lineas": resultado["lineas"]}, distintos=resultado["distintos"])
    yield {"evento": "fin", **resultado, "id": caso_id, "archivo": archivo.filename or "", "tapado": tapado,
           "enmascarado": enmascarado, "mock": os.getenv("MOCK_EXTRACTOR") == "1"}


@app.post(API_LABORATORIO + "/correr")
async def api_laboratorio_correr(request: Request, archivo: UploadFile = File(...), tipo: str = Form("recibo"),
                                 modelos: list[str] = Form([]), tapar: str = Form(""), nota: str = Form("")):
    """El ensayo entero en una respuesta (ver _laboratorio_correr)."""
    final = None
    async for ev in _laboratorio_correr(request, archivo, tipo, modelos, tapar, nota):
        if ev["evento"] == "fin":
            final = {k: v for k, v in ev.items() if k != "evento"}
    return final


@app.post(API_LABORATORIO + "/correr/{rid}/detener")
def api_laboratorio_detener(request: Request, rid: str, payload: dict = Body(...)):
    """Deja de esperar a UN modelo (o a todos, con `"todo": true`) de una
    corrida en curso: queda en el ensayo como "detenido desde la pantalla" y
    el resultado sale con los que sí contestaron."""
    _exigir_herramientas(request)
    if rid not in _CORRIDAS_LABORATORIO:
        raise HTTPException(404, "Esa corrida ya terminó o no existe.")
    _CORRIDAS_LABORATORIO[rid].add("*" if payload.get("todo") else str(payload.get("clave") or ""))
    return {"ok": True}


@app.post(API_LABORATORIO + "/correr-en-vivo")
async def api_laboratorio_correr_en_vivo(request: Request, archivo: UploadFile = File(...), tipo: str = Form("recibo"),
                                         modelos: list[str] = Form([]), tapar: str = Form(""), nota: str = Form("")):
    """Lo mismo, transmitido: una línea JSON por evento (NDJSON), para que la
    pantalla muestre cada modelo a medida que termina en vez de una espera
    muda de hasta tres minutos. Lo que puede fallar ANTES de empezar (pase,
    archivo, modelos) falla con su HTTP normal: el primer evento se arma
    antes de abrir la respuesta."""
    import json
    gen = _laboratorio_correr(request, archivo, tipo, modelos, tapar, nota)
    primero = await gen.__anext__()

    async def cuerpo():
        yield json.dumps(primero, ensure_ascii=False) + "\n"
        try:
            async for ev in gen:
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except HTTPException as e:
            yield json.dumps({"evento": "error", "detail": e.detail}, ensure_ascii=False) + "\n"
    return StreamingResponse(cuerpo(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


def _ensayo_resumen(c) -> dict:
    lecturas = (c.real or {}).get("lecturas", [])
    return {"id": c.id, "creado": c.creado, "quien": c.quien, "tipo": c.grilla, "archivo": c.banco,
            "nota": c.nota, "distintos": c.distintos, "estado": c.estado,
            "estado_cambiado": c.estado_cambiado, "estado_quien": c.estado_quien,
            "tapado": bool((c.entrada or {}).get("tapado")), "mock": bool((c.entrada or {}).get("mock")),
            "modelos": [{"clave": f["clave"], "nombre": f["nombre"], "ok": f.get("ok", False),
                         "costo_txt": f.get("costo_txt", "—"), "duracion_txt": f.get("duracion_txt", "—"),
                         "iguales": f.get("iguales"), "campos": f.get("campos"), "error": f.get("error")}
                        for f in lecturas]}


@app.get(API_LABORATORIO + "/ensayos")
def api_laboratorio_ensayos(request: Request):
    _exigir_herramientas(request)
    casos = db.casos_herramienta(HERRAMIENTA_LABORATORIO)
    return {"ensayos": [_ensayo_resumen(c) for c in casos], "estados": db.ESTADOS_CASO,
            "resumen": laboratorio_modelos.resumen_por_modelo([{"real": c.real, "estado": c.estado} for c in casos])}


@app.get(API_LABORATORIO + "/ensayos/{caso_id}")
def api_laboratorio_ensayo(request: Request, caso_id: int):
    _exigir_herramientas(request)
    c = db.caso_herramienta(HERRAMIENTA_LABORATORIO, caso_id)
    if not c:
        raise HTTPException(404, "No existe ese ensayo.")
    real = c.real or {}
    return {**_ensayo_resumen(c), "entrada": c.entrada, "real": real, "diferencias": c.diferencias,
            "analisis": laboratorio_modelos.analisis(real.get("lecturas", []), (c.diferencias or {}).get("lineas"),
                                                     real.get("referencia"),
                                                     sorted({d["etiqueta"] for f in real.get("lecturas", [])
                                                             for d in f.get("resumen", []) if d.get("ref_sola")}))}


@app.post(API_LABORATORIO + "/ensayos/{caso_id}/estado")
def api_laboratorio_ensayo_estado(request: Request, caso_id: int, payload: dict = Body(...)):
    quien = _exigir_herramientas(request)
    try:
        if not db.cambiar_estado_caso(HERRAMIENTA_LABORATORIO, caso_id, str(payload.get("estado") or ""), quien):
            raise HTTPException(404, "No existe ese ensayo.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.get("/entornos/herramientas/laboratorio/ensayos.csv")
def entornos_laboratorio_csv(request: Request):
    """Una fila por modelo y ensayo: es la planilla para comparar en frío."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    import csv
    import io
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    w.writerow(["ensayo", "creado", "quien", "estado", "tipo", "archivo", "tapado", "simulado", "proveedor", "modelo",
                "leyo", "tokens_entrada", "tokens_salida", "duracion_ms", "costo_usd", "campos_iguales",
                "campos", "confianza", "error", "nota"])
    for c in db.casos_herramienta(HERRAMIENTA_LABORATORIO):
        base = [c.id, c.creado, c.quien, c.estado, c.grilla, c.banco,
                "si" if (c.entrada or {}).get("tapado") else "no", "si" if (c.entrada or {}).get("mock") else "no"]
        for f in (c.real or {}).get("lecturas", []):
            costo = f.get("costo")
            w.writerow(base + [f.get("proveedor_nombre", ""), f["nombre"], "si" if f.get("ok") else "no",
                               f.get("tokens_entrada", 0), f.get("tokens_salida", 0), f.get("duracion_ms", 0),
                               "" if costo is None else f"{costo:.6f}".replace(".", ","),
                               f.get("iguales", ""), f.get("campos", ""), f.get("confianza", ""),
                               f.get("error", ""), c.nota])
    contenido = "﻿" + salida.getvalue()
    return BinResponse(contenido.encode("utf-8"), media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="ensayos-laboratorio-{fechas.hoy_texto()}.csv"'})


# ==================== Herramienta "Verificación de identidad" ====================
# Prueba interna (2026-11-11, pedido de SDN): el flujo de identidad que algún día
# puede ir en la app del afiliado (selfie + foto del DNI + datos), corrido acá
# donde lo ve solo quien tiene el pase. Motor en identidad.py; ninguna ruta de la
# app real lo importa. Las imágenes NO se guardan: salen hacia Didit y vuelven
# estados y puntajes, y el caso guardado no lleva CUIL, nombre ni DNI.
HERRAMIENTA_IDENTIDAD = identidad.HERRAMIENTA
API_IDENTIDAD = "/api/entornos/herramientas/identidad"
IDENTIDAD_MIMES_CARA = ("image/jpeg", "image/png", "image/webp")
IDENTIDAD_MIMES_DOC = IDENTIDAD_MIMES_CARA + ("application/pdf",)


@app.get("/entornos/herramientas/identidad", response_class=HTMLResponse)
def entornos_identidad(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("identidad.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "estados": db.ESTADOS_CASO, "api": API_IDENTIDAD,
    })


@app.get(API_IDENTIDAD + "/estado")
def api_identidad_estado(request: Request):
    _exigir_herramientas(request)
    return {"configurado": identidad.configurado(), "sandbox": identidad.es_sandbox(),
            "guarda_sesion": identidad.guardar_sesion(), "tope_intentos": identidad.tope_intentos(),
            "pasos": [{"clave": c, "nombre": n, "gasta": g} for c, n, g in identidad.PASOS]}


async def _imagen_identidad(archivo, tope: int, permitidos: tuple, que: str):
    """(nombre, bytes, mime) de una imagen subida, o None si no vino. 422 con
    un texto que entiende quien la subió si pesa de más o no es del tipo."""
    if archivo is None or not archivo.filename:
        return None
    datos = await archivo.read()
    if not datos:
        return None
    if len(datos) > tope:
        raise HTTPException(422, f"{que} pesa más de {tope // 1048576} MB.")
    mime = (archivo.content_type or "").split(";")[0].strip().lower()
    if mime not in permitidos:
        raise HTTPException(422, f"{que}: formato no admitido (usá JPG, PNG o WebP"
                                 + (" o PDF" if "application/pdf" in permitidos else "") + ").")
    return ("imagen" + {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                        "application/pdf": ".pdf"}[mime], datos, mime)


@app.post(API_IDENTIDAD + "/verificar")
async def api_identidad_verificar(request: Request, selfie: UploadFile = File(None), frente: UploadFile = File(None),
                                  dorso: UploadFile = File(None), cuil: str = Form(""), dni: str = Form(""),
                                  nombre: str = Form(""), apellido: str = Form(""), nacimiento: str = Form(""),
                                  genero: str = Form(""), pasos: list[str] = Form([]), nota: str = Form("")):
    """Corre los pasos y guarda el caso (solo resultados). Los pasos que gastan
    se cortan apenas uno rechaza, y hay un tope de intentos por persona y hora
    (`IDENTIDAD_TOPE_INTENTOS`) para que probar no sea una canilla abierta."""
    quien = _exigir_herramientas(request)
    if not identidad.configurado():
        raise HTTPException(422, "Falta la variable DIDIT_API_KEY en este entorno.")
    claves_validas = {c for c, _, _ in identidad.PASOS}
    pedidos = [p for p in dict.fromkeys(pasos) if p in claves_validas] or None
    cuil = cuit.normalizar(cuil)
    declarado = {"cuil": cuil, "dni": dni, "nombre": nombre.strip(), "apellido": apellido.strip(),
                 "nacimiento": nacimiento, "genero": genero.strip().upper()}
    img_selfie = await _imagen_identidad(selfie, identidad.TOPE_CARA_BYTES, IDENTIDAD_MIMES_CARA, "La selfie")
    img_frente = await _imagen_identidad(frente, identidad.TOPE_DOCUMENTO_BYTES, IDENTIDAD_MIMES_DOC, "El frente del DNI")
    img_dorso = await _imagen_identidad(dorso, identidad.TOPE_DOCUMENTO_BYTES, IDENTIDAD_MIMES_DOC, "El dorso del DNI")
    if img_selfie is None or img_frente is None:
        raise HTTPException(422, "Faltan la selfie o el frente del DNI.")
    if identidad.intentos_usados(cuil) >= identidad.tope_intentos():
        raise HTTPException(429, "Ese CUIL ya usó sus intentos de esta hora. Probá más tarde o subí el tope "
                                 "(IDENTIDAD_TOPE_INTENTOS).")
    try:
        resultado = await run_in_threadpool(identidad.correr, declarado, img_selfie, img_frente, img_dorso,
                                            None, pedidos)
    except Exception as e:
        print(f"[identidad] fallo inesperado: {type(e).__name__}: {e}")
        raise HTTPException(502, "No se pudo completar la verificación.")
    gasto = identidad.gasto_estimado(resultado["pasos"])
    if gasto:
        identidad.anotar_intento(cuil)
    distintos = sum(1 for p in resultado["pasos"] for c in (p.get("chequeos") or []) if c["ok"] is False)
    caso_id = db.guardar_caso_herramienta(
        herramienta=HERRAMIENTA_IDENTIDAD, quien=quien, grilla="sandbox" if identidad.es_sandbox() else "real",
        banco="", nota=str(nota or "").strip()[:2000],
        entrada={"pasos": pedidos or "todos", "llamadas_pagas": gasto, "sandbox": identidad.es_sandbox(),
                 "tiene_dorso": img_dorso is not None, "guarda_sesion": identidad.guardar_sesion(),
                 "bytes": {"selfie": len(img_selfie[1]), "frente": len(img_frente[1]),
                           "dorso": len(img_dorso[1]) if img_dorso else 0}},
        esperado={}, real=resultado, diferencias={}, distintos=distintos)
    return {**resultado, "id": caso_id, "llamadas_pagas": gasto, "sandbox": identidad.es_sandbox(),
            "intentos": {"usados": identidad.intentos_usados(cuil), "tope": identidad.tope_intentos()}}


@app.get(API_IDENTIDAD + "/casos")
def api_identidad_casos(request: Request):
    _exigir_herramientas(request)
    return {"casos": [{"id": c.id, "creado": c.creado, "quien": c.quien, "estado": c.estado, "nota": c.nota,
                       "modo": c.grilla, "veredicto": ((c.real or {}).get("veredicto") or {}).get("resultado"),
                       "motivos": ((c.real or {}).get("veredicto") or {}).get("motivos", []),
                       "ms": (c.real or {}).get("ms"), "llamadas_pagas": (c.entrada or {}).get("llamadas_pagas", 0)}
                      for c in db.casos_herramienta(HERRAMIENTA_IDENTIDAD)]}


@app.post(API_IDENTIDAD + "/casos/{caso_id}/estado")
def api_identidad_caso_estado(request: Request, caso_id: int, payload: dict = Body(...)):
    quien = _exigir_herramientas(request)
    try:
        if not db.cambiar_estado_caso(HERRAMIENTA_IDENTIDAD, caso_id, str(payload.get("estado") or ""), quien):
            raise HTTPException(404, "No existe ese caso.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


# Afiliación en línea, PRUEBA (2026-12-01, pedido de SDN): el procedimiento que un
# delegado haría con una persona que quiere afiliarse (DNI, selfie, recibo de
# hasta 6 meses, firma en pantalla), con la marca de La Bancaria y SIN guardar
# nada en la base: se muestran el procedimiento y las validaciones. Reglas puras
# en afiliacion.py; identidad con el motor de identidad.py y el recibo con el
# mismo extractor de /api/leer.
API_AFILIACION = "/api/entornos/herramientas/afiliacion"
AFILIACION_SINDICATO_DEFECTO = "La Bancaria"


def _marca_afiliacion() -> dict:
    """La marca del sindicato de la prueba (el que se llame «Bancaria»); sin él,
    solo el nombre y los colores neutros."""
    try:
        with db.get_session() as s:
            sind = s.exec(select(Sindicato.id).where(Sindicato.nombre.ilike("%bancaria%"))
                          .order_by(Sindicato.id)).first()
        marca = db.marca_sindicato(sind) if sind else {}
    except Exception:
        marca = {}
    return {"nombre": marca.get("nombre") or AFILIACION_SINDICATO_DEFECTO,
            "id": marca.get("id"), "logo": marca.get("logo") or "", "logo_v": marca.get("logo_v") or 0,
            "color_base": marca.get("color_base") or "#152238",
            "color_primario": marca.get("color_primario") or "#1a4f8b",
            "color_acento": marca.get("color_acento") or "#ffb020"}


@app.get("/entornos/herramientas/afiliacion-prueba", response_class=HTMLResponse)
def entornos_afiliacion(request: Request):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    return templates.TemplateResponse("afiliacion.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "sindicato": _marca_afiliacion(), "api": API_AFILIACION,
        "antiguedad": afiliacion.texto_antiguedad(),
    })


@app.get(API_AFILIACION + "/estado")
def api_afiliacion_estado(request: Request):
    _exigir_herramientas(request)
    return {"configurado": identidad.configurado(), "sandbox": identidad.es_sandbox(),
            "tope_intentos": identidad.tope_intentos(), "meses_recibo": afiliacion.MESES_MAX_RECIBO,
            "fases": [{"clave": c, "nombre": n, "gasta": g} for c, n, g in afiliacion.FASES],
            "sindicato": _marca_afiliacion()["nombre"]}


async def _leer_recibo_afiliacion(contenido: bytes, mime: str, declarado: dict, sindicato_id=None):
    """Lee el recibo con la IA de siempre (mismo enmascarado, mismo registro de
    uso, tipo «herramienta») y devuelve (recibo, ms). El CUIL y el nombre que se
    le taparon a la IA se rearman con lo que se leyó acá. `sindicato_id`: a quién
    se le anota el gasto (la afiliación real; la herramienta de prueba, a nadie)."""
    t0 = time.perf_counter()
    conocidos = None
    if preparacion.modo() != "apagado":
        conocidos = preparacion.E.Conocidos(
            cuil=declarado["cuil"], nombre=("%s %s" % (declarado["apellido"], declarado["nombre"])).strip())
    prep = await _preparar_para_ia(contenido, mime, conocidos, sindicato_id, "herramienta")
    try:
        recibo, uso = await run_in_threadpool(extraer, contenido, mime, db.modelo_ia("recibos"),
                                              **_para_la_ia(prep))
    except Exception as e:
        _registrar_uso_fallido(e, sindicato_id, "", "herramienta")
        raise
    db.registrar_uso_ia(sindicato_id, "", "herramienta", uso["modelo"], uso["tokens_entrada"], uso["tokens_salida"],
                        uso.get("duracion_ms", 0), uso.get("tokens_cache_lectura", 0),
                        uso.get("tokens_cache_escritura", 0))
    if prep.tapado:
        preparacion.rearmar_recibo(recibo, prep.analisis, conocidos, lambda _cuit: None)
    return recibo, int((time.perf_counter() - t0) * 1000)


@app.post(API_AFILIACION + "/verificar")
async def api_afiliacion_verificar(request: Request, selfie: UploadFile = File(None), frente: UploadFile = File(None),
                                   dorso: UploadFile = File(None), recibo: UploadFile = File(None),
                                   cuil: str = Form(""), dni: str = Form(""), nombre: str = Form(""),
                                   apellido: str = Form(""), nacimiento: str = Form(""), genero: str = Form("")):
    """Corre el procedimiento en orden barato→caro y corta apenas algo se rechaza:
    datos locales, recibo (lectura de IA) y los cuatro pasos de identidad. No
    guarda nada: ni imágenes ni el resultado."""
    _exigir_herramientas(request)
    if not identidad.configurado():
        raise HTTPException(422, "Falta la variable DIDIT_API_KEY en este entorno.")
    cuil = cuit.normalizar(cuil)
    declarado = {"cuil": cuil, "dni": dni, "nombre": nombre.strip(), "apellido": apellido.strip(),
                 "nacimiento": nacimiento, "genero": genero.strip().upper()}
    img_selfie = await _imagen_identidad(selfie, identidad.TOPE_CARA_BYTES, IDENTIDAD_MIMES_CARA, "La selfie")
    img_frente = await _imagen_identidad(frente, identidad.TOPE_DOCUMENTO_BYTES, IDENTIDAD_MIMES_DOC, "El frente del DNI")
    img_dorso = await _imagen_identidad(dorso, identidad.TOPE_DOCUMENTO_BYTES, IDENTIDAD_MIMES_DOC, "El dorso del DNI")
    img_recibo = await _imagen_identidad(recibo, afiliacion.TOPE_RECIBO_BYTES, IDENTIDAD_MIMES_DOC, "El recibo")
    if img_selfie is None or img_frente is None or img_recibo is None:
        raise HTTPException(422, "Faltan la selfie, el frente del DNI o el recibo.")
    if identidad.intentos_usados(cuil) >= identidad.tope_intentos():
        raise HTTPException(429, "Ese CUIL ya usó sus intentos de esta hora. Probá más tarde o subí el tope "
                                 "(IDENTIDAD_TOPE_INTENTOS).")
    t0 = time.perf_counter()
    fases = []

    def fase(clave, estado, chequeos=None, **extra):
        fases.append({"clave": clave, "estado": estado, "chequeos": chequeos or [], **extra})

    def sin_correr(desde):
        vistos = {f["clave"] for f in fases}
        for c, _n, _g in afiliacion.FASES:
            if c not in vistos and c in desde:
                fase(c, "sin_correr")

    cortar_identidad = ("documento", "vida", "cara", "renaper")
    locales = identidad.chequeos_locales(declarado)
    if any(c["ok"] is False for c in locales):
        fase("local", "rechazado", locales)
        sin_correr(("recibo",) + cortar_identidad)
        return _cierre_afiliacion(fases, t0, 0, "rechazar", None)
    fase("local", "aprobado", locales)

    gastos = 0
    try:
        leido, ms = await _leer_recibo_afiliacion(img_recibo[1], img_recibo[2], declarado)
    except HTTPException:
        raise
    except Exception:
        fase("recibo", "error", [{"clave": "lectura", "ok": None,
                                  "detalle": "No se pudo leer el recibo: probá con otra foto o el PDF original."}])
        sin_correr(cortar_identidad)
        return _cierre_afiliacion(fases, t0, 0, "revisar", None)
    gastos += 1
    chequeo = afiliacion.chequear_recibo(leido, declarado, fechas.hoy_texto())
    fase("recibo", chequeo["estado"], chequeo["chequeos"], ms=ms)
    if chequeo["estado"] == "rechazado":
        sin_correr(cortar_identidad)
        identidad.anotar_intento(cuil)
        return _cierre_afiliacion(fases, t0, gastos, "rechazar", chequeo["resumen"])

    try:
        res = await run_in_threadpool(identidad.correr, declarado, img_selfie, img_frente, img_dorso, None, None)
    except Exception as e:
        print(f"[afiliacion] fallo inesperado: {type(e).__name__}: {e}")
        raise HTTPException(502, "No se pudo completar la verificación.")
    gastos += identidad.gasto_estimado(res["pasos"])
    identidad.anotar_intento(cuil)
    estados = res["veredicto"]["estados"]
    for p in res["pasos"]:
        if p["clave"] == "local":
            continue
        fase(p["clave"], estados[p["clave"]], p.get("chequeos") or [], ms=p.get("ms") or 0,
             motivo=p.get("motivo") or p.get("error") or "")
    final = afiliacion.resultado_final(res["veredicto"]["resultado"], chequeo["estado"])
    return _cierre_afiliacion(fases, t0, gastos, final, chequeo["resumen"], res["veredicto"].get("motivos") or [])


def _cierre_afiliacion(fases: list, t0: float, gastos: int, resultado: str, recibo: dict, motivos=None):
    """La respuesta de /verificar. Sin CUIL, nombre ni DNI. `puede_firmar`: lo que
    pasó (o quedó para revisar) deja seguir a la firma; un rechazo no."""
    for c, n, _g in afiliacion.FASES:
        if not any(f["clave"] == c for f in fases):
            fases.append({"clave": c, "estado": "sin_correr", "chequeos": []})
    orden = [c for c, _n, _g in afiliacion.FASES]
    fases.sort(key=lambda f: orden.index(f["clave"]))
    malos = [f"{n}: " + ("rechazado." if f["estado"] == "rechazado" else "pide revisión de una persona.")
             for f in fases for c, n, _g in afiliacion.FASES
             if f["clave"] == c and f["estado"] in ("rechazado", "revisar", "error")]
    return {"fases": fases, "resultado": resultado, "recibo": recibo or {}, "llamadas_pagas": gastos,
            "motivos": malos or list(motivos or []), "ms": int((time.perf_counter() - t0) * 1000),
            "sandbox": identidad.es_sandbox(), "puede_firmar": resultado != "rechazar",
            "intentos": None}


@app.post(API_AFILIACION + "/firmar")
def api_afiliacion_firmar(request: Request, payload: dict = Body(...)):
    """Mira la firma hecha en pantalla y, si tiene trazo, devuelve el cartel de
    bienvenida. No se guarda nada: la firma se mira y se descarta."""
    _exigir_herramientas(request)
    ok, motivo = afiliacion.firma_valida(afiliacion.firma_de_dataurl(payload.get("firma")))
    if not ok:
        raise HTTPException(422, motivo)
    marca = _marca_afiliacion()
    return {"ok": True, "mensaje": afiliacion.bienvenida(str(payload.get("nombre") or ""), marca["nombre"]),
            "sindicato": marca["nombre"]}


# ==================== Afiliación en línea por delegado ====================
# PLAN_AFILIACION_ONLINE.md (A1 a A22), contrato en docs/afiliacion/API.md.
# Un delegado (trabajador marcado en Trabajadores) muestra un QR efímero; la
# persona que lo escanea recibe un PASE firmado de 60 minutos (cookie
# `pase_afiliacion`) con el que completa el proceso desde su teléfono; la
# solicitud llega a la bandeja «Afiliaciones» del panel y recién al aceptarla
# nace la cuenta. Las pantallas son del bloque 2: acá solo está el servidor.
# Reglas: una sesión de base por request (la IA y Didit se llaman SIN una
# sesión abierta), un id de otro sindicato o fuera de alcance es 404, y nada
# de lo que la persona declara viaja en una respuesta que no sea suya.
from starlette.convertors import Convertor as _ConvertorStarlette, register_url_convertor as _registrar_convertor


class _TokenAfiliacionConvertor(_ConvertorStarlette):
    """El token del QR del delegado (22 caracteres url-safe). Con un convertor
    propio `/afiliarme/clave` (la pantalla de elegir la clave, bloque 2) no
    cae nunca en `/afiliarme/{token}`: una cadena corta no calza."""
    regex = r"[A-Za-z0-9_\-]{16,64}"

    def convert(self, value: str) -> str:
        return str(value)

    def to_string(self, value: str) -> str:
        return str(value)


_registrar_convertor("tokenafil", _TokenAfiliacionConvertor())

PASE_AFILIACION_COOKIE = "pase_afiliacion"
# Freno por IP propio (mails de código y códigos mal puestos): no comparte tabla
# con los logins ni con el registro.
_intentos_afiliacion: dict[str, list] = {}


def _afil_cfg(s, sindicato_id: int) -> dict:
    cfg = db.afil_configuracion(s, sindicato_id)
    cfg["meses_recibo"] = afiliacion.meses_validos(cfg.get("meses_recibo"))
    cfg["tope_diario"] = afiliacion.tope_valido(cfg.get("tope_diario"))
    cfg["texto"] = afiliacion.texto_disclaimer(cfg.get("disclaimer"), cfg.get("cuota_pct"), cfg.get("nombre", ""))
    return cfg


def _afil_quien(s, request: Request) -> str:
    u = s.get(UsuarioSindicato, _uid_sesion(request))
    return ((u.nombre or u.usuario) if u else "")[:120]


# ---------- Delegado (sesión de trabajador + módulo + es_delegado) ----------

def _afil_delegado_ctx(request: Request) -> dict:
    """Quién es el delegado de la sesión: 401 sin sesión, 403 si el módulo está
    apagado en su sindicato o no es delegado. Garantiza que tenga token."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(401, "Sin sesión")
    sid = _sindicato_activo_trabajador(request, cuil)
    if not sid:
        raise HTTPException(403, "Elegí tu sindicato")
    _exigir_modulo(sid, "afiliacion_online")
    token = db.token_credencial(cuil, sid)
    with db.get_session() as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil, Trabajador.sindicato_id == sid)).first()
        if not t or not t.es_delegado:
            raise HTTPException(403, "No sos delegado de tu sindicato.")
        cfg = _afil_cfg(s, sid)
        ctx = {"id": t.id, "sid": sid, "cuil": cuil, "token": token, "activo": bool(t.activo),
               "registrado": db.afil_tiene_clave(s, cuil), "cfg": cfg,
               "usados": db.afil_intentos_hoy(s, sid, t.id)}
    return ctx


def _afil_motivo_no_habilitado(ctx: dict) -> str:
    """Por qué el delegado no puede mostrar el QR ("" = puede)."""
    if not ctx["activo"] or not ctx["registrado"]:
        return "Tu usuario no está activo en el padrón."
    if not ctx["cfg"]["texto"]:
        return "Tu sindicato todavía no configuró la cuota sindical de la afiliación en línea."
    if not identidad.configurado():
        return "La verificación de identidad no está configurada en este entorno."
    if not ctx["token"]:
        return "No se pudo armar tu código."
    return ""


def _afil_qr(request: Request, ctx: dict) -> dict:
    codigo, vence_en = codigo_efimero(afiliacion.PREFIJO_QR + ctx["token"])
    url = "%s/afiliarme/%s?k=%s" % (_base_url(request), ctx["token"], codigo)
    return {"qr": qr_svg(url), "vence_en": vence_en}


@app.on_event("startup")
def _startup_afiliacion():
    """A5: las fotos de una solicitud pendiente se borran a los 30 días aunque
    nadie abra la bandeja. Nunca tumba el arranque (la tabla puede no existir
    todavía si el código llega antes que la migración)."""
    try:
        with db.get_session() as s:
            db.afil_limpiar(s)
            s.commit()
    except Exception as e:
        print(f"[afiliacion] no se pudo limpiar al arrancar ({type(e).__name__})")


def _afil_limpiar_seguro() -> None:
    try:
        with db.get_session() as s:
            db.afil_limpiar(s)
            s.commit()
    except Exception as e:
        print(f"[afiliacion] la limpieza falló ({type(e).__name__})")


@app.get("/api/app/afiliar/estado")
def api_app_afiliar_estado(request: Request):
    ctx = _afil_delegado_ctx(request)
    _afil_limpiar_seguro()
    motivo = _afil_motivo_no_habilitado(ctx)
    cuerpo = {"habilitado": not motivo, "motivo": motivo, "sindicato": ctx["cfg"]["nombre"],
              "usados_hoy": ctx["usados"], "tope_diario": ctx["cfg"]["tope_diario"]}
    if not motivo:
        cuerpo.update(_afil_qr(request, ctx))
    return cuerpo


@app.get("/api/app/afiliar/qr")
def api_app_afiliar_qr(request: Request):
    ctx = _afil_delegado_ctx(request)
    if _afil_motivo_no_habilitado(ctx):
        raise ErrorApp("E-AFIL-12")
    return _afil_qr(request, ctx)


@app.get("/api/app/afiliar/solicitudes")
def api_app_afiliar_solicitudes(request: Request):
    ctx = _afil_delegado_ctx(request)
    with db.get_session() as s:
        t = s.get(Trabajador, ctx["id"])
        return {"solicitudes": db.afil_de_delegado(s, t)}


# ---------- La persona: el pase ----------

@app.get("/afiliarme/{token:tokenafil}")
def afiliarme_entrada(request: Request, token: str, k: str = ""):
    """Valida el QR del delegado (código efímero firmado sobre `afiliar:` +
    token: el QR de la credencial NO sirve acá), deja el pase de 60 minutos en
    una cookie y redirige a `/afiliarme` para que el enlace con el código no
    quede en la barra del navegador. Un QR inválido o vencido, un delegado dado
    de baja o el módulo apagado dan el mismo `?e=qr`: no se dice cuál."""
    if _login_bloqueado(request, _intentos_afiliacion):
        return RedirectResponse("/afiliarme?e=frenado", status_code=303)
    destino = None
    if verificar_codigo_efimero(afiliacion.PREFIJO_QR + token, k):
        with db.get_session() as s:
            t = db.afil_delegado_por_token(s, token)
            t = db.afil_delegado_habilitado(s, t.id) if t else None
            if t:
                destino = {"d": t.id, "sid": t.sindicato_id}
    if not destino:
        _login_fallo(request, _intentos_afiliacion)
        return RedirectResponse("/afiliarme?e=qr", status_code=303)
    resp = RedirectResponse("/afiliarme", status_code=303)
    set_cookie_segura(resp, PASE_AFILIACION_COOKIE,
                      auth.firmar_paso(destino, minutos=afiliacion.PASE_MINUTOS,
                                       proposito=afiliacion.PROPOSITO_PASE),
                      max_age=afiliacion.PASE_MINUTOS * 60)
    return resp


def _afil_contexto(request: Request) -> dict:
    """El pase de la persona, vigente y atado a un delegado que SIGUE habilitado
    (activo, registrado y con el módulo prendido). Si no, 403 E-AFIL-01."""
    datos = auth.leer_paso(request.cookies.get(PASE_AFILIACION_COOKIE, ""), afiliacion.PROPOSITO_PASE)
    if not datos or not datos.get("d") or not datos.get("sid"):
        raise ErrorApp("E-AFIL-01")
    with db.get_session() as s:
        t = db.afil_delegado_habilitado(s, datos["d"])
        if not t or t.sindicato_id != datos["sid"]:
            raise ErrorApp("E-AFIL-01")
        cfg = _afil_cfg(s, t.sindicato_id)
        return {"delegado_id": t.id, "sid": t.sindicato_id, "cfg": cfg}


@app.get("/afiliarme")
def afiliarme_pagina(request: Request, e: str = ""):
    """La página de la persona que se afilia (bloque 2). Una sola pantalla con
    todos los pasos, que habla con `/api/afiliarme/*`. El servidor decide el
    ESTADO DE ENTRADA y la página dibuja solo ese: `qr` (el código venció o no
    sirve), `frenado` (demasiados intentos), `sinpase` (llegó sin escanear nada
    o el pase venció) o `ok`. Solo con pase vigente se pinta con la marca del
    sindicato del delegado; sin él, con la de Colm3na. Nunca se cachea."""
    entrada = "sinpase"
    marca, sid = {}, 0
    try:
        ctx = _afil_contexto(request)
        entrada, sid = "ok", ctx["sid"]
        marca = db.marca_sindicato(sid)
    except ErrorApp:
        entrada = e if e in ("qr", "frenado") else "sinpase"
    resp = templates.TemplateResponse("afiliarme.html", {
        "request": request, "entrada": entrada, "marca": marca, "sindicato": marca.get("nombre", "") if marca else "",
        "marca_plataforma": db.marca_plataforma(), "provincias": db.PROVINCIAS_AR,
        "pase_minutos": afiliacion.PASE_MINUTOS})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/afiliarme/localidades")
def api_afiliarme_localidades(request: Request, provincia: str = "", q: str = ""):
    """Sugerencias de localidad para quien se afilia (el mismo Georef del
    registro), solo con el pase de la afiliación vigente."""
    _afil_contexto(request)
    return {"localidades": geo.sugerir_localidades(provincia, q)}


@app.get("/api/afiliarme/estado")
def api_afiliarme_estado(request: Request):
    ctx = _afil_contexto(request)
    cfg = ctx["cfg"]
    marca = db.marca_sindicato(ctx["sid"])
    return {"sindicato": {"nombre": marca.get("nombre") or cfg["nombre"], "logo": marca.get("logo") or "",
                          "logo_v": marca.get("logo_v") or 0, "color_base": marca.get("color_base"),
                          "color_primario": marca.get("color_primario"), "color_acento": marca.get("color_acento")},
            "pasos": ["datos", "dni", "selfie", "recibo", "verificacion", "firma"],
            "meses_recibo": cfg["meses_recibo"], "antiguedad": afiliacion.texto_antiguedad(cfg["meses_recibo"]),
            "cuota_pct": cfg["cuota_pct"], "disclaimer": cfg["texto"],
            "canal_mail": correo.habilitado(), "listo": bool(cfg["texto"]) and identidad.configurado(),
            "sandbox": identidad.es_sandbox(), "pase_minutos": afiliacion.PASE_MINUTOS}


@app.post("/api/afiliarme/mail/codigo")
def api_afiliarme_mail_codigo(request: Request, payload: dict = Body(...)):
    """Manda el código de 6 dígitos al mail que la persona declara. Con el canal
    de mail apagado no manda nada y lo dice (`canal: false`): el mail queda sin
    confirmar y el sindicato lo ve así."""
    ctx = _afil_contexto(request)
    if _login_bloqueado(request, _intentos_afiliacion):
        raise ErrorApp("E-AFIL-15")
    mail = str(payload.get("mail") or "").strip().lower()
    if not correo.destino_valido(mail):
        raise ErrorApp("E-AFIL-08", "El mail no parece válido.")
    if not correo.habilitado():
        return {"ok": True, "canal": False}
    _login_fallo(request, _intentos_afiliacion)       # cada pedido cuenta
    with db.get_session() as s:
        fila, codigo = db.crear_codigo(s, "afiliacion", mail, "afiliacion", mail, "declarado", _ip_de(request))
        fila_id = fila.id
        s.commit()
    asunto, cuerpo = correo.texto_codigo_afiliacion(codigo, db.CODIGO_VIGENCIA_MINUTOS, ctx["cfg"]["nombre"])
    if not correo.enviar(mail, asunto, cuerpo):
        raise ErrorApp("E-REGISTRO-06")
    return {"ok": True, "canal": True, "pista": correo.pista(mail),
            "token": auth.firmar_paso({"cid": fila_id, "mail": mail, "d": ctx["delegado_id"]},
                                      minutos=db.CODIGO_VIGENCIA_MINUTOS + 5,
                                      proposito=afiliacion.PROPOSITO_MAIL)}


@app.post("/api/afiliarme/mail/confirmar")
def api_afiliarme_mail_confirmar(request: Request, payload: dict = Body(...)):
    ctx = _afil_contexto(request)
    if _login_bloqueado(request, _intentos_afiliacion):
        raise ErrorApp("E-AFIL-15")
    datos = auth.leer_paso(str(payload.get("token") or ""), afiliacion.PROPOSITO_MAIL)
    if not datos or datos.get("d") != ctx["delegado_id"]:
        raise ErrorApp("E-AFIL-07")
    with db.get_session() as s:
        res = db.verificar_codigo(s, int(datos.get("cid") or 0), str(payload.get("codigo") or ""))
    if res != "ok":
        _login_fallo(request, _intentos_afiliacion)
        raise ErrorApp("E-AFIL-07")
    return {"ok": True, "mail": datos["mail"],
            "mail_token": auth.firmar_paso({"mail": datos["mail"], "d": ctx["delegado_id"]},
                                           minutos=afiliacion.PASE_MINUTOS,
                                           proposito=afiliacion.PROPOSITO_MAIL_OK)}


def _afil_rechazo(resp: dict) -> dict:
    """La respuesta de una verificación rechazada: sin firma, sin solicitud y
    con el mensaje del catálogo."""
    resp["puede_firmar"] = False
    resp["codigo"] = "E-AFIL-05"
    resp["mensaje"] = errores.MENSAJES["E-AFIL-05"][1]
    return resp


_MIME_DE_TIPO = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "application/pdf"}


async def _imagen_afiliacion(archivo, tope: int, que: str, pdf: bool = True):
    """(nombre, bytes, mime) de un archivo de la afiliación, o None si no vino.
    El tipo sale del CONTENIDO (`imagenes.tipo_de_documento`, solo cabecera) y
    el mime que sigue es el detectado, nunca el que declara el cliente: lo que
    no es JPG, PNG, WEBP o PDF da E-IMAGEN-02 antes de gastar nada, y una
    imagen con demasiados píxeles E-IMAGEN-01. `pdf=False` (la selfie) no
    admite PDF."""
    if archivo is None or not archivo.filename:
        return None
    datos = await archivo.read()
    if not datos:
        return None
    if len(datos) > tope:
        raise HTTPException(422, f"{que} pesa más de {tope // 1048576} MB.")
    _exigir_imagen_manejable(datos, "")
    tipo = imagenes.tipo_de_documento(datos)
    if tipo == "pdf" and not pdf:
        raise ErrorApp("E-IMAGEN-02")
    return ("imagen" + {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "pdf": ".pdf"}[tipo], datos,
            _MIME_DE_TIPO[tipo])


def _afil_validar_declaracion(ctx: dict, campos: dict, mail_token: str) -> tuple:
    """LA validación de lo que la persona declara en el paso de datos: la usan
    `/api/afiliarme/datos` (sin gastar ni guardar nada) y `/api/afiliarme/verificar`
    (antes de la primera llamada paga), así no pueden diferir. Devuelve
    (limpios, mail, mail_confirmado, domicilio, errores): `errores` es
    {campo: mensaje} y quien llama contesta `_afil_422(errores)` si no está
    vacío. El CUIL con módulo 11 es E-IDENT-01 y un mail sin
    confirmar (con el canal prendido) E-AFIL-13."""
    limpios, errs = afiliacion.validar_datos(campos, fechas.hoy_texto())
    if _cuil_mal(limpios["cuil"]):
        raise ErrorApp("E-IDENT-01")
    mail = str(campos.get("mail") or "").strip().lower()
    if not correo.destino_valido(mail):
        errs["mail"] = "El mail no parece válido."
    elif len(mail) > afiliacion.TOPES_TEXTO["mail"]:
        errs["mail"] = "El mail es demasiado largo (hasta %d caracteres)." % afiliacion.TOPES_TEXTO["mail"]
    confirmado = False
    if correo.habilitado() and not errs.get("mail"):
        prueba = auth.leer_paso(mail_token, afiliacion.PROPOSITO_MAIL_OK)
        if not prueba or prueba.get("mail") != mail or prueba.get("d") != ctx["delegado_id"]:
            raise ErrorApp("E-AFIL-13")
        confirmado = True
    domicilio, errs_dom = afiliacion.validar_domicilio(campos.get("provincia"), campos.get("localidad"))
    errs.update(errs_dom)
    for faltante in geo.faltan_campos(domicilio):
        errs.setdefault(faltante, "Completá %s." % faltante.lower())
    return limpios, mail, confirmado, domicilio, errs


def _afil_422(errs: dict) -> JSONResponse:
    cuerpo = errores.cuerpo("E-AFIL-08")
    cuerpo["campos"] = errs
    return JSONResponse(status_code=422, content=cuerpo)


def _afil_exigir_libre(ctx: dict, cuil: str) -> None:
    """409 si el CUIL ya está afiliado a este sindicato (E-AFIL-02) o ya tiene
    una solicitud abierta (E-AFIL-03)."""
    with db.get_session() as s:
        ya = db.afil_ya_afiliado_o_pendiente(s, ctx["sid"], cuil)
    if ya == "afiliado":
        raise ErrorApp("E-AFIL-02")
    if ya == "pendiente":
        raise ErrorApp("E-AFIL-03")


@app.post("/api/afiliarme/datos")
def api_afiliarme_datos(request: Request, payload: dict = Body(...)):
    """Valida los datos del paso 1 sin gastar ni guardar nada: la misma
    validación que `/verificar` (`_afil_validar_declaracion`) más «ya estás
    afiliado» y «ya tenés una solicitud». Pide el pase vigente. Contestar que un
    CUIL ya está afiliado o tiene solicitud sirve para averiguar CUIL, así que
    cada una de esas respuestas cuenta para el freno por IP de la afiliación."""
    ctx = _afil_contexto(request)
    if _login_bloqueado(request, _intentos_afiliacion):
        raise ErrorApp("E-AFIL-15")
    campos = {c: payload.get(c) for c in ("cuil", "dni", "nombre", "apellido", "nacimiento", "genero",
                                           "telefono", "mail", "provincia", "localidad")}
    limpios, _mail, _conf, _dom, errs = _afil_validar_declaracion(ctx, campos, str(payload.get("mail_token") or ""))
    if errs:
        return _afil_422(errs)
    try:
        _afil_exigir_libre(ctx, limpios["cuil"])
    except ErrorApp:
        _login_fallo(request, _intentos_afiliacion)
        raise
    return {"ok": True}


@app.post("/api/afiliarme/verificar")
async def api_afiliarme_verificar(request: Request, selfie: UploadFile = File(None), frente: UploadFile = File(None),
                                  dorso: UploadFile = File(None), recibo: UploadFile = File(None),
                                  cuil: str = Form(""), dni: str = Form(""), nombre: str = Form(""),
                                  apellido: str = Form(""), nacimiento: str = Form(""), genero: str = Form(""),
                                  mail: str = Form(""), mail_token: str = Form(""), telefono: str = Form(""),
                                  provincia: str = Form(""), localidad: str = Form("")):
    """Corre las verificaciones (barato → caro, corta al primer rechazo) y, si
    pasan o quedan para revisar, deja la solicitud en `verificada` con una
    referencia firmada para `firmar`. Un rechazo NO guarda nada de la persona
    (A14): solo el intento. Antes de gastar: módulo y pase (403), datos (422),
    ya afiliado o pendiente (409), tope por CUIL y por día del delegado (429)."""
    ctx = _afil_contexto(request)
    cfg = ctx["cfg"]
    if not cfg["texto"] or not identidad.configurado():
        raise ErrorApp("E-AFIL-12")
    limpios, mail, confirmado, domicilio, errs = _afil_validar_declaracion(ctx, {
        "cuil": cuil, "dni": dni, "nombre": nombre, "apellido": apellido, "nacimiento": nacimiento,
        "genero": genero, "telefono": telefono, "mail": mail, "provincia": provincia, "localidad": localidad},
        mail_token)
    if errs:
        return _afil_422(errs)
    declarado = {**limpios, "mail": mail}
    img_selfie = await _imagen_afiliacion(selfie, identidad.TOPE_CARA_BYTES, "La selfie", pdf=False)
    img_frente = await _imagen_afiliacion(frente, identidad.TOPE_DOCUMENTO_BYTES, "El frente del DNI")
    img_dorso = await _imagen_afiliacion(dorso, identidad.TOPE_DOCUMENTO_BYTES, "El dorso del DNI")
    img_recibo = await _imagen_afiliacion(recibo, afiliacion.TOPE_RECIBO_BYTES, "El recibo")
    if img_selfie is None or img_frente is None or img_recibo is None:
        raise ErrorApp("E-AFIL-08", "Faltan la selfie, el frente del DNI o el recibo.")
    # Lo que se guarda para quien revise, ya achicado: así una imagen rota se
    # rechaza ANTES de gastar una llamada.
    guardables = {}
    for tipo, im in (("dni_frente", img_frente), ("dni_dorso", img_dorso), ("selfie", img_selfie),
                     ("recibo", img_recibo)):
        if im is not None:
            datos_g, mime_g, _n = _adjunto_achicado(im[1], im[2], im[0])
            guardables[tipo] = (datos_g, mime_g)
    _afil_exigir_libre(ctx, limpios["cuil"])
    if identidad.intentos_usados(limpios["cuil"]) >= identidad.tope_intentos():
        raise ErrorApp("E-AFIL-15")

    t0 = time.perf_counter()
    fases = []

    def fase(clave, estado, chequeos=None, **extra):
        fases.append({"clave": clave, "estado": estado, "chequeos": chequeos or [], **extra})

    def sin_correr(desde):
        vistos = {f["clave"] for f in fases}
        for c, _n, _g in afiliacion.FASES:
            if c not in vistos and c in desde:
                fase(c, "sin_correr")

    cortar_identidad = ("documento", "vida", "cara", "renaper")
    locales = identidad.chequeos_locales(declarado)
    if any(c["ok"] is False for c in locales):
        fase("local", "rechazado", locales)
        sin_correr(("recibo",) + cortar_identidad)
        with db.get_session() as s:
            d = db.afil_delegado_habilitado(s, ctx["delegado_id"])
            if d:
                db.afil_anotar_intento(s, d, "rechazar", 0)
        return _afil_rechazo(_cierre_afiliacion(fases, t0, 0, "rechazar", None))
    fase("local", "aprobado", locales)

    with db.get_session() as s:
        d = db.afil_delegado_habilitado(s, ctx["delegado_id"])
        if not d:
            raise ErrorApp("E-AFIL-01")
        intento_id = db.afil_reservar_intento(s, d, cfg["tope_diario"])      # E-AFIL-04 si ya llegó al tope

    resultado_intento, gastos = "error", 0
    # A10: todo intento que llega a una llamada paga cuenta para los dos topes
    # (el diario del delegado y el del CUIL por hora), salga como salga.
    identidad.anotar_intento(limpios["cuil"])
    try:
        try:
            gastos += 1                      # llegó a la lectura paga: cuenta aunque falle
            leido, ms = await _leer_recibo_afiliacion(img_recibo[1], img_recibo[2], declarado, ctx["sid"])
        except HTTPException:
            gastos -= 1                      # un rechazo nuestro, antes de llamar a nadie
            raise
        except Exception:
            fase("recibo", "error", [{"clave": "lectura", "ok": None,
                                      "detalle": "No se pudo leer el recibo: probá con otra foto o el PDF original."}])
            sin_correr(cortar_identidad)
            resp = _cierre_afiliacion(fases, t0, 0, "revisar", None)
            resp.update({"resultado": "error", "puede_firmar": False,
                         "motivos": ["No pudimos leer el recibo: probá con otra foto o con el PDF original."]})
            return resp
        chequeo = afiliacion.chequear_recibo(leido, declarado, fechas.hoy_texto(), cfg["meses_recibo"])
        fase("recibo", chequeo["estado"], chequeo["chequeos"], ms=ms)
        if chequeo["estado"] == "rechazado":
            sin_correr(cortar_identidad)
            resultado_intento = "rechazar"
            return _afil_rechazo(_cierre_afiliacion(fases, t0, gastos, "rechazar", chequeo["resumen"]))
        try:
            res = await run_in_threadpool(identidad.correr, declarado, img_selfie, img_frente, img_dorso, None, None)
        except Exception as e:
            print(f"[afiliarme] fallo inesperado: {type(e).__name__}: {e}")
            raise HTTPException(502, "No se pudo completar la verificación. Probá de nuevo en un momento.")
        gastos += identidad.gasto_estimado(res["pasos"])
        estados = res["veredicto"]["estados"]
        for p in res["pasos"]:
            if p["clave"] == "local":
                continue
            fase(p["clave"], estados[p["clave"]], p.get("chequeos") or [], ms=p.get("ms") or 0,
                 motivo=p.get("motivo") or p.get("error") or "")
        final = afiliacion.resultado_final(res["veredicto"]["resultado"], chequeo["estado"])
        resp = _cierre_afiliacion(fases, t0, gastos, final, chequeo["resumen"], res["veredicto"].get("motivos") or [])
        resultado_intento = final
        if final == "rechazar":
            return _afil_rechazo(resp)
        recibo_guardado = {**(chequeo["resumen"] or {}),
                           "cuit_empleador": cuit.normalizar(((leido.get("empleador") or {}).get("cuit")))}
        datos_solicitud = {**limpios, "mail": mail, "mail_confirmado": confirmado,
                           "provincia": domicilio["provincia"], "localidad": domicilio["localidad"]}
        with db.get_session() as s:
            d = db.afil_delegado_habilitado(s, ctx["delegado_id"])
            if not d:
                raise ErrorApp("E-AFIL-01")
            sol = db.afil_crear_verificada(s, d, datos_solicitud, final, resp["fases"], recibo_guardado, guardables,
                                           disclaimer=cfg["texto"], cuota_pct=cfg["cuota_pct"])
            sol_id = sol.id
            s.commit()
        resp["solicitud"] = auth.firmar_paso({"sol": sol_id, "d": ctx["delegado_id"], "sid": ctx["sid"]},
                                             minutos=afiliacion.PASE_MINUTOS,
                                             proposito=afiliacion.PROPOSITO_SOLICITUD)
        resp["disclaimer"] = cfg["texto"]
        return resp
    finally:
        with db.get_session() as s:
            db.afil_cerrar_intento(s, intento_id, resultado_intento, gastos)


@app.post("/api/afiliarme/firmar")
def api_afiliarme_firmar(request: Request, payload: dict = Body(...)):
    """Firma en pantalla + disclaimer aceptado: `verificada` → `pendiente`. La
    referencia (`solicitud`) la firmó el servidor al verificar y solo sirve con
    el mismo pase: una referencia de otra persona, de otro delegado o vencida
    es E-AFIL-06."""
    ctx = _afil_contexto(request)
    ref = auth.leer_paso(str(payload.get("solicitud") or ""), afiliacion.PROPOSITO_SOLICITUD)
    if (not ref or ref.get("d") != ctx["delegado_id"] or ref.get("sid") != ctx["sid"]
            or not isinstance(ref.get("sol"), int)):
        raise ErrorApp("E-AFIL-06")
    if payload.get("acepto") is not True:
        raise ErrorApp("E-AFIL-08", "Para enviar la solicitud tenés que aceptar el texto.")
    firma = afiliacion.firma_de_dataurl(payload.get("firma"))
    ok, motivo = afiliacion.firma_valida(firma)
    if not ok:
        raise HTTPException(422, motivo)
    cfg = ctx["cfg"]
    if not cfg["texto"]:
        raise ErrorApp("E-AFIL-12")      # el sindicato dejó la función sin cuota o sin texto: no se firma
    with db.get_session() as s:
        # El texto y el porcentaje quedaron congelados al verificar: lo que la
        # persona leyó es lo que se guarda, aunque el sindicato lo haya cambiado.
        sol = db.afil_firmar(s, ctx["sid"], ref["sol"], firma)
        mail, nombre = sol.mail, sol.nombre
        s.commit()
    _login_ok(request, _intentos_afiliacion)
    return {"ok": True, "estado": "pendiente", "mail": correo.pista(mail) if mail else "",
            "mensaje": "Recibimos tu solicitud. Cuando %s la revise, te avisamos por mail%s."
                       % (cfg["nombre"], " a " + correo.pista(mail) if mail else "")}


# ---------- Elegir la clave (enlace del mail de aceptación) ----------

def _afil_enlace_clave(request: Request, sindicato_id: int, solicitud_id: int) -> str:
    token = auth.firmar_paso({"sol": solicitud_id, "sid": sindicato_id},
                             minutos=afiliacion.CLAVE_ENLACE_DIAS * 24 * 60,
                             proposito=afiliacion.PROPOSITO_CLAVE)
    return "%s/afiliarme/clave?t=%s" % (_base_url(request), token)


def _afil_mandar_aceptada(request: Request, sindicato_id: int, solicitud_id: int, mail: str,
                          nombre_sindicato: str, cuenta_existente: bool) -> bool:
    """El mail de bienvenida con el enlace para elegir la clave (sin enlace si la
    persona ya tenía cuenta). Sin mail o con el canal apagado devuelve False."""
    if not mail or not correo.habilitado() or not correo.destino_valido(mail):
        return False
    enlace = "" if cuenta_existente else _afil_enlace_clave(request, sindicato_id, solicitud_id)
    asunto, cuerpo = correo.texto_afiliacion_aceptada(nombre_sindicato, enlace, afiliacion.CLAVE_ENLACE_DIAS,
                                                      cuenta_existente)
    return bool(correo.enviar(mail, asunto, cuerpo))


@app.get("/afiliarme/clave")
def afiliarme_clave_pagina(request: Request, t: str = ""):
    """La pantalla de elegir la clave (enlace del mail de aceptación). Dice si el
    enlace sirve antes de pedir nada; no lleva datos de la persona."""
    datos = auth.leer_paso(t, afiliacion.PROPOSITO_CLAVE)
    nombre = ""
    if datos and isinstance(datos.get("sol"), int):
        with db.get_session() as s:
            nombre = db.afil_clave_pendiente(s, datos.get("sid") or 0, datos["sol"]) or ""
    resp = templates.TemplateResponse("afiliarme_clave.html", {
        "request": request, "valido": bool(nombre), "sindicato": nombre, "token": t if nombre else "",
        "marca_plataforma": db.marca_plataforma(), "clave_minima": 8})
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.get("/api/afiliarme/clave")
def api_afiliarme_clave_valida(request: Request, t: str = ""):
    """¿El enlace del mail sirve todavía? Para que la pantalla lo diga antes de
    pedirle la clave. No devuelve ningún dato de la persona."""
    datos = auth.leer_paso(t, afiliacion.PROPOSITO_CLAVE)
    if not datos or not isinstance(datos.get("sol"), int):
        return {"valido": False}
    with db.get_session() as s:
        nombre = db.afil_clave_pendiente(s, datos.get("sid") or 0, datos["sol"])
    return {"valido": bool(nombre), "sindicato": nombre or ""}


@app.post("/afiliarme/clave")
def afiliarme_clave(request: Request, payload: dict = Body(...)):
    if _login_bloqueado(request, _intentos_afiliacion):
        raise ErrorApp("E-AFIL-15")
    clave = str(payload.get("clave") or "")
    if len(clave) < 8 or clave != str(payload.get("repetir") or ""):
        raise ErrorApp("E-AFIL-14")
    datos = auth.leer_paso(str(payload.get("t") or ""), afiliacion.PROPOSITO_CLAVE)
    if not datos or not isinstance(datos.get("sol"), int):
        _login_fallo(request, _intentos_afiliacion)
        raise ErrorApp("E-AFIL-11")
    with db.get_session() as s:
        cuenta = db.afil_fijar_clave(s, datos.get("sid") or 0, datos["sol"], auth.hashear_clave(clave))
        if cuenta is None:
            _login_fallo(request, _intentos_afiliacion)
            raise ErrorApp("E-AFIL-11")
        s.commit()
    return {"ok": True, "ir": "/ingresar"}


# ---------- El panel: bandeja «Afiliaciones» ----------

def _afil_sid_modulo(request: Request) -> int:
    sid = exigir_sindicato(request)
    _exigir_modulo(sid, "afiliacion_online")
    return sid


@app.get("/admin/afiliaciones/lista")
def admin_afiliaciones_lista(request: Request, estado: str = "", q: str = "", pagina: int = 1):
    sid = _afil_sid_modulo(request)
    alcance = _alcance_de(request)
    with db.get_session() as s:
        lista = db.afil_lista(s, sid, alcance, estado, q, pagina)
        s.commit()                       # la limpieza perezosa
    return lista


@app.get("/admin/afiliaciones/configuracion")
def admin_afiliaciones_configuracion(request: Request):
    sid = _afil_sid_modulo(request)
    _exigir_super_admin(request)
    with db.get_session() as s:
        cfg = _afil_cfg(s, sid)
    return {"cuota_pct": cfg["cuota_pct"], "disclaimer": cfg["disclaimer"], "meses_recibo": cfg["meses_recibo"],
            "tope_diario": cfg["tope_diario"], "texto": cfg["texto"], "muestra": afiliacion.DISCLAIMER_MUESTRA,
            "tope_texto": afiliacion.TOPE_DISCLAIMER, "didit": identidad.configurado()}


@app.post("/admin/afiliaciones/configuracion")
def admin_afiliaciones_configuracion_guardar(request: Request, payload: dict = Body(...)):
    sid = _afil_sid_modulo(request)
    _exigir_super_admin(request)
    errs = {}
    pct = meses = tope = 0
    try:
        pct = float(str(payload.get("cuota_pct") if payload.get("cuota_pct") is not None else 0).replace(",", "."))
        if not 0 <= pct <= 100:
            raise ValueError
    except (TypeError, ValueError):
        errs["cuota_pct"] = "Escribí un porcentaje entre 0 y 100, por ejemplo 2 o 1,5."
    try:
        meses = int(payload.get("meses_recibo") or afiliacion.MESES_RECIBO_DEFECTO)
        if not 1 <= meses <= 36:
            raise ValueError
    except (TypeError, ValueError):
        errs["meses_recibo"] = "Escribí un número de meses entre 1 y 36."
    try:
        tope = int(payload.get("tope_diario") or afiliacion.TOPE_DIARIO_DEFECTO)
        if not 1 <= tope <= 500:
            raise ValueError
    except (TypeError, ValueError):
        errs["tope_diario"] = "Escribí un tope entre 1 y 500."
    texto = str(payload.get("disclaimer") or "").strip()
    if len(texto) > afiliacion.TOPE_DISCLAIMER:
        errs["disclaimer"] = "El texto es demasiado largo (hasta %d caracteres)." % afiliacion.TOPE_DISCLAIMER
    # Un texto propio tiene que DECIR la cuota: con el marcador o escribiendo el
    # mismo porcentaje que se guarda en este pedido (los dos van juntos, así un
    # texto no puede quedar diciendo una cuota vieja). Con la cuota mal escrita
    # no hay contra qué comparar: se corrige eso primero.
    sin_marcador = (bool(texto) and not errs.get("disclaimer") and not errs.get("cuota_pct")
                    and not afiliacion.dice_la_cuota(texto, pct))
    if sin_marcador:
        errs["disclaimer"] = afiliacion.error_de_texto_sin_cuota(pct)
    if errs:
        # Un solo mensaje por campo; el JSON lleva `campos` para ponerlo junto al campo.
        solo_marcador = sin_marcador and set(errs) == {"disclaimer"}
        return JSONResponse(status_code=400 if solo_marcador else 422,
                            content={"detail": " ".join(errs.values()), "codigo": "E-AFIL-08", "campos": errs})
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        sind.afiliacion_cuota_pct = pct
        sind.afiliacion_disclaimer = texto
        sind.afiliacion_meses_recibo = meses
        sind.afiliacion_tope_diario = tope
        s.add(sind)
        s.commit()
    return {"ok": True}


_ID_MAX = 2147483647          # un entero de 32 bits: más que eso no existe


def _id_valido(n, mensaje: str = "No existe.") -> int:
    """Un id de la URL o del cuerpo: fuera del rango de un entero de 32 bits (o no
    positivo, o no entero) no puede existir, así que es 404 y nunca llega a la
    base. Lo que sí llegara con un número fuera de rango lo ataja
    `numero_fuera_de_rango`."""
    if not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= _ID_MAX:
        raise HTTPException(404, mensaje)
    return n


def _afil_id(n) -> int:
    return _id_valido(n, "No existe esa solicitud.")


def _afil_solicitud_o_404(s, request: Request, sid: int, solicitud_id: int):
    _afil_id(solicitud_id)
    sol = db.afil_solicitud_de(s, sid, solicitud_id, _alcance_de(request))
    if not sol:
        raise HTTPException(404, "No existe esa solicitud.")
    return sol


@app.get("/admin/afiliaciones/{solicitud_id}")
def admin_afiliacion_detalle(request: Request, solicitud_id: int):
    sid = _afil_sid_modulo(request)
    with db.get_session() as s:
        sol = _afil_solicitud_o_404(s, request, sid, solicitud_id)
        return db.afil_detalle(s, sol, _alcance_de(request))


@app.get("/admin/afiliaciones/{solicitud_id}/imagen/{tipo}")
def admin_afiliacion_imagen(request: Request, solicitud_id: int, tipo: str):
    """La foto de una solicitud PENDIENTE, solo como descarga autenticada. Cada
    vez que se abre queda anotado quién y cuándo (A20)."""
    sid = _afil_sid_modulo(request)
    with db.get_session() as s:
        sol = _afil_solicitud_o_404(s, request, sid, solicitud_id)
        hallada = db.afil_imagen(s, sol, tipo, _afil_quien(s, request))
        if not hallada:
            raise HTTPException(404, "Esa imagen ya no está disponible.")
        s.commit()
    datos, mime = hallada
    return BinResponse(content=datos, media_type=mime or "application/octet-stream",
                       headers={"Content-Disposition": 'attachment; filename="afiliacion-%d-%s"' % (solicitud_id, tipo),
                                "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/admin/afiliaciones/{solicitud_id}/firma")
def admin_afiliacion_firma(request: Request, solicitud_id: int):
    """La firma que dibujó la persona (PNG). Queda para siempre con la solicitud."""
    sid = _afil_sid_modulo(request)
    with db.get_session() as s:
        sol = _afil_solicitud_o_404(s, request, sid, solicitud_id)
        firma = db.afil_firma(s, sol)
    if not firma:
        raise HTTPException(404, "Esta solicitud no tiene firma.")
    return BinResponse(content=firma, media_type="image/png",
                       headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.post("/admin/afiliaciones/{solicitud_id}/aceptar")
def admin_afiliacion_aceptar(request: Request, solicitud_id: int, payload: dict = Body(default={})):
    sid = _afil_sid_modulo(request)
    _afil_id(solicitud_id)
    alcance = _alcance_de(request)
    with db.get_session() as s:
        quien = _afil_quien(s, request)
        res = db.afil_aceptar(s, sid, solicitud_id, alcance, quien, (payload or {}).get("seccional_id"))
        if not res:
            raise HTTPException(404, "No existe esa solicitud.")
        sol = res["sol"]
        mail, nombre_sind = sol.mail, db.afil_configuracion(s, sid).get("nombre", "")
        existente = res["cuenta_existente"]
        s.commit()
    enviado = _afil_mandar_aceptada(request, sid, solicitud_id, mail, nombre_sind, existente)
    return {"ok": True, "estado": "aceptada", "mail_enviado": enviado, "cuenta_existente": existente,
            "mail": correo.pista(mail) if mail else ""}


@app.post("/admin/afiliaciones/{solicitud_id}/rechazar")
def admin_afiliacion_rechazar(request: Request, solicitud_id: int, payload: dict = Body(...)):
    sid = _afil_sid_modulo(request)
    _afil_id(solicitud_id)
    motivo = afiliacion.sin_control((payload or {}).get("motivo"), 500) if isinstance(payload, dict) else ""
    if not motivo:
        raise ErrorApp("E-AFIL-08", "Escribí el motivo del rechazo (es interno: la persona no lo ve).")
    alcance = _alcance_de(request)
    with db.get_session() as s:
        sol = db.afil_rechazar(s, sid, solicitud_id, alcance, _afil_quien(s, request), motivo)
        if not sol:
            raise HTTPException(404, "No existe esa solicitud.")
        mail, nombre_sind = sol.mail, db.afil_configuracion(s, sid).get("nombre", "")
        s.commit()
    enviado = False
    if mail and correo.habilitado() and correo.destino_valido(mail):
        asunto, cuerpo = correo.texto_afiliacion_rechazada(nombre_sind)
        enviado = bool(correo.enviar(mail, asunto, cuerpo))
    return {"ok": True, "estado": "rechazada", "mail_enviado": enviado}


@app.post("/admin/afiliaciones/{solicitud_id}/reenviar")
def admin_afiliacion_reenviar(request: Request, solicitud_id: int):
    """Reenvía el mail de aceptación (con enlace nuevo) a una solicitud ACEPTADA
    cuya persona todavía no eligió su clave."""
    sid = _afil_sid_modulo(request)
    with db.get_session() as s:
        sol = _afil_solicitud_o_404(s, request, sid, solicitud_id)
        if sol.estado != "aceptada":
            raise ErrorApp("E-AFIL-09")
        pendiente = db.afil_clave_pendiente(s, sid, solicitud_id)
        mail, nombre_sind = sol.mail, db.afil_configuracion(s, sid).get("nombre", "")
    if not pendiente:
        raise ErrorApp("E-AFIL-11")
    enviado = _afil_mandar_aceptada(request, sid, solicitud_id, mail, nombre_sind, False)
    return {"ok": True, "mail_enviado": enviado}


@app.post("/admin/trabajador/delegado")
def admin_trabajador_delegado(request: Request, trabajador_id: int = Form(...), es_delegado: str = Form("")):
    """El tilde «Delegado» del padrón (A8). Lo ponen el Super Admin y el Admin
    de Seccional (este, solo sobre su seccional: un afiliado de otra es 404).
    NO depende del módulo `afiliacion_online`: ser delegado es un dato de la
    persona en el gremio y se marca siempre; lo que sí pide el módulo es la
    pestaña «Afiliar» de su app (`_afiliar_disponible`)."""
    sid = exigir_sindicato(request)
    alcance = _alcance_de(request)
    if not 0 < trabajador_id <= _ID_MAX:
        raise HTTPException(404, "No existe esa persona en tu padrón.")
    with db.get_session() as s:
        t = s.get(Trabajador, trabajador_id)
        if not t or t.sindicato_id != sid or not db.en_alcance(alcance, t.seccional_id):
            raise HTTPException(404, "No existe esa persona en tu padrón.")
        t.es_delegado = str(es_delegado).strip().lower() in ("1", "true", "on", "si", "sí")
        s.add(t)
        s.commit()
        return {"ok": True, "es_delegado": t.es_delegado}


# ==================== Solapa "Observabilidad" ====================
# La app es la PUERTA, no el motor (docs/chat/2026-09-19-plan-observabilidad.md,
# regla 0): las mediciones, las alertas y los mails viven en Grafana Cloud, fuera
# de Render. Si esta pantalla no carga, los avisos igual salen y el tablero se
# abre directo en Grafana. Acá solo se ve el estado y se cambian dos ajustes:
# el mail de aviso y cada cuánto se repite el recordatorio. Solo Pruebas, por ahora.


def _exigir_observabilidad(request: Request):
    _exigir_landing()
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")
    if entorno.ENTORNO != "pruebas":
        raise HTTPException(400, "La observabilidad se administra solo desde Pruebas por ahora: "
                                 "se replica a Demo cuando esté validada.")


@app.get("/api/entornos/observabilidad")
def api_entornos_observabilidad(request: Request):
    """Estado del semáforo, configuración de avisos y enlaces, en una sola llamada."""
    _exigir_observabilidad(request)
    return observabilidad_panel.estado()


@app.post("/entornos/observabilidad/config")
def entornos_observabilidad_config(request: Request, payload: dict = Body(...)):
    """Cambia el mail de aviso y el intervalo de repetición en Grafana."""
    _exigir_observabilidad(request)
    try:
        return observabilidad_panel.guardar(
            payload.get("email", ""), payload.get("repeat_interval", ""),
            bool(payload.get("avisar_al_resolverse", True)))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except observabilidad_panel.ErrorObservabilidad as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        print(f"[observabilidad] no se pudo guardar: {type(e).__name__}: {e}")
        raise HTTPException(502, "Grafana no aceptó el cambio. Revisá que el token de configuración siga vigente.")


@app.post("/entornos/observabilidad/probar-telegram")
def entornos_observabilidad_probar_telegram(request: Request):
    """Un mensaje de prueba al chat de Telegram configurado, directo desde la app."""
    _exigir_observabilidad(request)
    if not telegram.configurado():
        raise HTTPException(503, "Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en este servicio.")
    if not telegram.enviar(f"✅ Prueba de Colm3na ({entorno.ENTORNO}): los avisos por Telegram funcionan. "
                           f"{fechas.ahora_texto()}"):
        raise HTTPException(502, "Telegram no aceptó el mensaje: revisá el token y que le hayas escrito al bot.")
    return {"ok": True, "detalle": "Mensaje enviado: revisá Telegram."}


@app.post("/entornos/observabilidad/resumen-ahora")
def entornos_observabilidad_resumen_ahora(request: Request):
    """Manda el resumen del día ya mismo (el mismo texto que sale a la hora fija)."""
    _exigir_observabilidad(request)
    if not telegram.configurado():
        raise HTTPException(503, "Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en este servicio.")
    if not resumen_diario.enviar_ahora():
        raise HTTPException(502, "Telegram no aceptó el resumen.")
    return {"ok": True, "detalle": "Resumen enviado: revisá Telegram."}


@app.post("/entornos/observabilidad/probar-mail")
def entornos_observabilidad_probar_mail(request: Request):
    """Manda un mail de prueba al punto de contacto vigente (uno por minuto)."""
    _exigir_observabilidad(request)
    try:
        return {"ok": True, "detalle": observabilidad_panel.probar_mail()}
    except ValueError as e:
        raise HTTPException(429, str(e))
    except observabilidad_panel.ErrorObservabilidad as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        print(f"[observabilidad] no se pudo mandar la prueba: {type(e).__name__}: {e}")
        raise HTTPException(502, "Grafana no pudo mandar el mail de prueba.")


@app.post("/entornos/observabilidad/actualizar-metricas")
def entornos_observabilidad_actualizar(request: Request):
    """Trae las métricas de Render y las deja en Grafana ahora (una vez por minuto)."""
    _exigir_observabilidad(request)
    try:
        return {"ok": True, **observabilidad_panel.actualizar_metricas()}
    except ValueError as e:
        raise HTTPException(429, str(e))
    except observabilidad_panel.ErrorObservabilidad as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        print(f"[observabilidad] no se pudo actualizar las métricas: {type(e).__name__}: {e}")
        raise HTTPException(502, "No se pudo actualizar las métricas.")


@app.get("/api/entornos/observabilidad/sentry")
def api_entornos_observabilidad_sentry(request: Request, forzar: int = 0):
    """El reporte de errores de Sentry (aparte del resto de la pestaña: consulta a un tercero y no
    tiene que demorar el estado de Grafana)."""
    _exigir_observabilidad(request)
    return sentry_panel.estado(forzar=bool(forzar))


@app.get("/api/entornos/observabilidad/sentry/evento/{evento_id}")
def api_entornos_observabilidad_sentry_evento(request: Request, evento_id: str):
    """El detalle de un error (archivo, línea y etiquetas), para leerlo sin iniciar sesión en Sentry."""
    _exigir_observabilidad(request)
    try:
        return sentry_panel.detalle(evento_id)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except sentry_panel.ErrorSentry as e:
        raise HTTPException(502, str(e))


@app.get("/api/entornos/observabilidad/metricas")
def api_entornos_observabilidad_metricas(request: Request, rango: str = "6h", forzar: int = 0):
    """Los gráficos del tablero de Grafana, para verlos en la pestaña sin iniciar sesión en Grafana."""
    _exigir_observabilidad(request)
    try:
        return metricas_panel.estado(rango, forzar=bool(forzar))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/entornos/observabilidad/sentry-prueba")
def entornos_observabilidad_sentry_prueba(request: Request):
    """Manda un error de prueba a Sentry y espera a verlo llegar."""
    _exigir_observabilidad(request)
    try:
        return {"ok": True, **sentry_panel.mandar_prueba()}
    except ValueError as e:
        raise HTTPException(429, str(e))
    except sentry_panel.ErrorSentry as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        print(f"[observabilidad] no se pudo mandar la prueba a Sentry: {type(e).__name__}: {e}")
        raise HTTPException(502, "No se pudo mandar la prueba a Sentry.")


@app.get("/api/entornos/tests")
def api_entornos_tests(request: Request):
    """Lista para el polling de la sección Tests -- se refresca sola cada
    pocos segundos mientras haya alguno corriendo."""
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")
    return {"tests": db.tests_carga_recientes(20), "servidor": render_admin.estado_servidor()}


@app.get("/api/entornos/tests/{test_id}")
def api_entornos_test_detalle(request: Request, test_id: int):
    if not _pase_landing(request):
        raise HTTPException(403, "Ingresá el PIN de la landing.")
    fila = db.test_carga_por_id(test_id)
    if not fila:
        raise HTTPException(404, "No existe ese test.")
    return fila


def _analisis_resumen(resumen: list) -> dict:
    """Marca cada escalón contra el objetivo (p95 < 1000ms y errores <1%,
    el mismo criterio de carga/INFORME.md) y busca el último que lo
    cumple -- para que la página de detalle diga la baranda de ESE test
    en una frase, no solo la tabla cruda."""
    filas = []
    ultimo_sano = None
    for f in resumen or []:
        p95 = f.get("p95")
        err = f.get("errores_pct") or 0
        cumple = p95 is not None and p95 < 1000 and err < 1
        if cumple:
            ultimo_sano = f.get("escalon")
        filas.append({**f, "cumple": cumple})
    return {"filas": filas, "ultimo_sano": ultimo_sano}


def _vista_test(fila: dict) -> dict:
    """Normaliza para la plantilla las DOS formas que puede tener un test:

    - Experimento publicado desde carga/experimentos.json: el resumen ya
      viene como fases (lecturas, recibos, lectores en paralelo), cada una
      con sus escalones y la carga medida de web y de Postgres, más el
      veredicto y la conclusión ya redactados desde esos mismos números.
    - Test rápido disparado con el botón (carga/correr_job.py): el resumen
      es una lista plana de escalones de un solo tipo, sin métricas de
      servidor. Se envuelve en una fase única para que la página sea una
      sola, sin dos plantillas que puedan divergir."""
    resumen = fila.get("resumen") or []
    params = fila.get("parametros") or {}
    if fila.get("tipo") == "exactitud":
        return {
            "es_exactitud": True, "es_experimento": True, "fases": [],
            "recibos": resumen, "totales": params.get("totales") or {},
            "causas": params.get("causas") or [],
            "config": params.get("config") or {},
            "veredicto": params.get("veredicto") or "",
            "veredicto_ok": bool(params.get("veredicto_ok")),
            "conclusion": params.get("conclusion") or "",
            "objetivo": params.get("objetivo") or "",
            "advertencias": params.get("advertencias") or [],
            "titulo": params.get("nombre") or f"Test #{fila.get('id')}",
            "subtitulo": params.get("subtitulo") or "",
            "inicio_ba": params.get("inicio_ba") or "",
            "fin_ba": params.get("fin_ba") or "",
        }
    es_experimento = bool(resumen) and isinstance(resumen[0], dict) and "filas" in resumen[0]
    if es_experimento:
        return {
            "es_experimento": True,
            "fases": resumen,
            "config": params.get("config") or {},
            "veredicto": params.get("veredicto") or "",
            "conclusion": params.get("conclusion") or "",
            "objetivo": params.get("objetivo") or "",
            "advertencias": params.get("advertencias") or [],
            "titulo": params.get("nombre") or f"Test #{fila.get('id')}",
            "subtitulo": params.get("subtitulo") or "",
            "inicio_ba": params.get("inicio_ba") or "",
            "fin_ba": params.get("fin_ba") or "",
        }
    analisis = _analisis_resumen(resumen)
    unidad = "recibos simultáneos" if fila.get("tipo") == "recibos" else "usuarios concurrentes"
    fase = {
        "clave": fila.get("tipo") or "lecturas",
        "titulo": "Recibos" if fila.get("tipo") == "recibos" else "Lecturas",
        "detalle": "", "unidad": unidad, "filas": analisis["filas"],
        "carga": None, "carga_medida": False, "muestras_bajas": False,
        "inicio_ba": "", "fin_ba": "", "duracion_min": None,
    }
    if analisis["ultimo_sano"]:
        veredicto = (f"Cumple el objetivo (p95 por debajo de 1 s y menos de 1% de "
                     f"errores) hasta {analisis['ultimo_sano']} {unidad}.")
    else:
        veredicto = ("Ningún escalón cumplió el objetivo (p95 por debajo de 1 s y "
                     "menos de 1% de errores).")
    return {
        "es_experimento": False,
        "fases": [fase] if analisis["filas"] else [],
        "config": params.get("config") or {},
        "veredicto": veredicto if analisis["filas"] else "",
        "conclusion": "", "objetivo": "", "advertencias": [],
        "titulo": f"Test #{fila.get('id')}", "subtitulo": "",
        "inicio_ba": fila.get("creado_en") or "", "fin_ba": "",
    }


@app.get("/entornos/tests/{test_id}", response_class=HTMLResponse)
def entornos_test_detalle(request: Request, test_id: int):
    """Página de detalle de UN test corrido: config real que tenía el
    servidor en ese momento, parámetros, resultados y si cumplió el
    objetivo -- lo que carga/INFORME.md explica para la corrida de
    referencia, pero por cada corrida rápida disparada desde acá."""
    _exigir_landing()
    if not _pase_landing(request):
        # _siguiente_seguro solo reconoce /recursos/... -- sin pase, vuelve
        # a la landing general (con el PIN puesto, la lista de tests queda
        # ahí mismo para volver a entrar).
        return RedirectResponse("/entornos#tests-pruebas", status_code=303)
    fila = db.test_carga_por_id(test_id)
    if not fila:
        raise HTTPException(404, "No existe ese test.")
    return templates.TemplateResponse("test_detalle.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "t": fila, "v": _vista_test(fila), "url_informe": URL_INFORME_COMPLETO,
    })


@app.get("/entornos/informe", response_class=HTMLResponse)
def entornos_informe(request: Request):
    """Los cuatro tests comparados: tablas, gráfico, diagnóstico y
    recomendaciones. TODO se genera desde carga/experimentos.json (ver
    carga/informe.py), los mismos datos que muestran las páginas de cada
    test -- antes era HTML escrito a mano que se parchaba después de cada
    corrida y terminó contradiciéndose entre secciones."""
    _exigir_landing()
    if not _pase_landing(request):
        return RedirectResponse("/entornos#tests-pruebas", status_code=303)
    from carga import informe as informe_carga
    return templates.TemplateResponse("informe_completo.html", {
        "request": request, "inf": informe_carga.construir(),
    })


# ================= Recursos: la documentación del proyecto en la landing =================
# Pedido de Sd (2026-09-07): los documentos del proyecto (planes, guías,
# videos) estaban repartidos entre el celular, la nube y la PC. La landing
# los junta bajo "Recursos", cada uno con miniatura, descripción de una
# línea y fecha, y permite subir uno nuevo desde ahí mismo. Qué es un
# recurso, de dónde salen y por qué la landing pide un PIN está en
# recursos.py y entorno.py; el detalle en HISTORIAL.md, "Recursos en la
# landing" y "PIN de la landing".

def _exigir_landing() -> None:
    """Las rutas de recursos existen donde existe la landing (local/
    pruebas) y en ningún otro lado, igual que /entornos."""
    if not entorno.MUESTRA_DISTINTIVO:
        raise HTTPException(404, "No existe en este entorno")


def _pase_landing(request: Request) -> bool:
    """Puede ver la landing y abrir, subir y quitar recursos: sesión de
    plataforma vigente (usuario nominal) o, si el PIN sigue habilitado
    (transición), el pase de 30 días que dejó el PIN. Al cerrar R1 el PIN
    queda apagado y solo la sesión nominal abre la landing; así los pases
    viejos dejan de valer sin esperar a que expiren."""
    if sesion_actual(request, "plataforma"):
        return True
    return (entorno.PIN_LANDING_HABILITADO
            and recursos.pase_valido(request.cookies.get(recursos.COOKIE_PASE, "")))


def _exigir_pase(request: Request):
    """Sin pase: un <form> o un clic vuelven a la landing, que muestra la
    pantalla del PIN; una llamada fetch recibe el 403 de siempre. Si lo que
    se pidió fue abrir un recurso (GET), la puerta se acuerda del destino y
    después del PIN abre ese documento: un enlace directo a
    /recursos/.../archivo funciona con solo el PIN."""
    if _pase_landing(request):
        return None
    if _es_navegacion_de_pagina(request):
        destino = _siguiente_seguro(request.url.path) if request.method == "GET" else ""
        cola = f"?siguiente={quote(destino, safe='')}" if destino else ""
        return RedirectResponse(f"/entornos{cola}", status_code=303)
    raise HTTPException(403, "Ingresá el PIN de la landing para abrir los recursos.")


def _siguiente_seguro(destino: str) -> str:
    """Solo se vuelve a un recurso de esta misma app: un path que empiece
    con /recursos/ (sin esquema ni host, para que nadie use la puerta del
    PIN como redirección abierta hacia otro sitio). Cualquier otra cosa
    equivale a "sin destino" y se va a la landing."""
    return destino if destino.startswith("/recursos/") and not destino.startswith("/recursos//") else ""


def _error_recurso(request: Request, codigo: str, mensaje: str):
    """Errores de validación del alta: el <form> sin JS vuelve a la landing
    con el aviso; el fetch del JS lee el JSON y lo muestra al lado del botón."""
    if _es_navegacion_de_pagina(request):
        return RedirectResponse(f"/entornos?aviso={codigo}#alta", status_code=303)
    return JSONResponse(status_code=400, content={"detail": mensaje, "codigo": codigo})


def _bytes_con_rango(request: Request, datos: bytes, mime: str, nombre: str,
                     cache: str = "private, max-age=86400",
                     disposicion: str = "inline") -> BinResponse:
    """Sirve bytes de la base respetando `Range` (un solo rango), que es lo
    que el reproductor del navegador manda para adelantar un video o un
    audio: sin 206 se puede reproducir pero no saltar. Los archivos del
    repositorio no pasan por acá (FileResponse ya lo hace solo)."""
    total = len(datos)
    cabeceras = {"Cache-Control": cache, "Accept-Ranges": "bytes",
                 "Content-Disposition": f"{disposicion}; filename*=UTF-8''{quote(nombre or 'recurso')}"}
    rango = request.headers.get("range", "")
    if rango.startswith("bytes=") and "," not in rango:
        desde, _, hasta = rango[6:].partition("-")
        try:
            inicio = int(desde) if desde else max(0, total - int(hasta))
            fin = min(int(hasta), total - 1) if (hasta and desde) else total - 1
        except ValueError:
            inicio, fin = 0, total - 1
        if 0 <= inicio <= fin < total:
            cabeceras["Content-Range"] = f"bytes {inicio}-{fin}/{total}"
            return BinResponse(content=datos[inicio:fin + 1], media_type=mime,
                               status_code=206, headers=cabeceras)
        return BinResponse(status_code=416, headers={"Content-Range": f"bytes */{total}"})
    return BinResponse(content=datos, media_type=mime, headers=cabeceras)


@app.post("/recursos")
async def recursos_subir(
    request: Request,
    titulo: str = Form(""), descripcion: str = Form(""), fecha: str = Form(""),
    fragmento: str = Form(""), url: str = Form(""),
    archivo: UploadFile = File(None), miniatura: UploadFile = File(None),
):
    """Alta desde la landing: un archivo (hasta recursos.TAMANIO_MAX) o un
    enlace, con título, descripción de una línea, fecha del documento,
    ancla opcional y miniatura opcional. La miniatura la arma el JS de la
    landing para imágenes y videos; para el resto la elige quien sube, o
    la landing dibuja una portada con el título."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    titulo = (titulo or "").strip()
    url = (url or "").strip()
    if not titulo:
        return _error_recurso(request, "titulo", "Falta el título.")
    if url and not (url.startswith("http://") or url.startswith("https://")):
        return _error_recurso(request, "enlace", "El enlace tiene que empezar con http:// o https://.")
    datos, nombre, mime = None, "", ""
    if archivo and archivo.filename:
        # El tamaño se mira antes de leer: un archivo enorme no tiene que
        # pasar entero por memoria para ser rechazado.
        if (archivo.size or 0) > recursos.TAMANIO_MAX:
            return _error_recurso(request, "tamanio",
                                  f"El archivo supera los {recursos.TAMANIO_MAX // (1024 * 1024)} MB.")
        datos = await archivo.read()
        if len(datos) > recursos.TAMANIO_MAX:
            return _error_recurso(request, "tamanio",
                                  f"El archivo supera los {recursos.TAMANIO_MAX // (1024 * 1024)} MB.")
        if not datos:
            return _error_recurso(request, "vacio", "El archivo está vacío.")
        nombre = Path(archivo.filename).name
        mime = recursos.mime_de(archivo.content_type, nombre)
    if not datos and not url:
        return _error_recurso(request, "archivo", "Elegí un archivo o pegá un enlace.")
    mini_datos, mini_mime = None, ""
    if miniatura and miniatura.filename:
        mini_datos = await miniatura.read()
        mini_mime = (miniatura.content_type or "").lower()
        if not mini_datos or not mini_mime.startswith("image/") or len(mini_datos) > 2 * 1024 * 1024:
            return _error_recurso(request, "miniatura", "La miniatura tiene que ser una imagen de hasta 2 MB.")
    recurso_id = db.guardar_recurso(
        titulo=titulo[:200], descripcion=(descripcion or "").strip()[:200],
        fecha=recursos.leer_fecha(fecha),
        tipo=recursos.tipo_de(mime, nombre, url) if datos else "enlace",
        url=url if not datos else "", nombre_archivo=nombre, mime=mime, archivo_datos=datos,
        miniatura_datos=mini_datos, miniatura_mime=mini_mime,
        fragmento=recursos.normalizar_fragmento(fragmento),
    )
    # `n=` hace única la URL de cada alta: si la landing ya estaba en
    # "?aviso=agregado", cambiar solo el #ancla no recargaría la página.
    destino = f"/entornos?aviso=agregado&n={recurso_id}#recurso-{recurso_id}"
    if _es_navegacion_de_pagina(request):
        return RedirectResponse(destino, status_code=303)
    return JSONResponse({"ok": True, "id": recurso_id, "ir": destino})


@app.post("/recursos/{recurso_id}/quitar")
def recursos_quitar(recurso_id: int, request: Request):
    """Solo los subidos: los del repositorio se quitan con un commit."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    if not db.borrar_recurso(recurso_id):
        raise HTTPException(404, "No existe ese recurso")
    return RedirectResponse("/entornos?aviso=quitado#recursos", status_code=303)


def _es_html(mime: str | None, nombre: str | None) -> bool:
    return (mime or "").startswith("text/html") or (nombre or "").lower().endswith((".html", ".htm"))


def _html_autocontenido(datos: bytes, clave: str, nombre: str) -> BinResponse:
    """La descarga de un HTML: un solo archivo con las fuentes (y lo que se
    pueda) embebido, para que abra igual mandado por WhatsApp o por mail
    (empaquetar.py). Lo que no se pudo traer queda como estaba."""
    return BinResponse(content=empaquetar.empaquetar_bytes(datos, clave),
                       media_type="text/html; charset=utf-8",
                       headers={"Cache-Control": "private, no-cache",
                                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre or 'recurso.html')}"})


@app.get("/recursos/{ref}/archivo")
def recursos_archivo(ref: str, request: Request, descargar: bool = False):
    """Abre el recurso: `ref` es la clave de uno del repositorio
    (recursos.SEMILLA) o el id de uno subido. Un enlace redirige a su URL.
    Pide el pase: son documentos internos. Con `?descargar=1` sale como
    adjunto (el botón de bajar de la ficha) en vez de abrirse en la pestaña."""
    _exigir_landing()
    disposicion = "attachment" if descargar else "inline"
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    if ref.isdigit():
        r = db.recurso(int(ref))
        if not r:
            raise HTTPException(404, "No existe ese recurso")
        if not r.archivo_datos:
            if r.url:
                return RedirectResponse(r.url, status_code=303)
            raise HTTPException(404, "Ese recurso no tiene archivo")
        if descargar and _es_html(r.mime, r.nombre_archivo):
            return _html_autocontenido(r.archivo_datos, f"base:{r.id}:{len(r.archivo_datos)}",
                                       r.nombre_archivo)
        return _bytes_con_rango(request, r.archivo_datos, r.mime or "application/octet-stream",
                                r.nombre_archivo, disposicion=disposicion)
    item = recursos.del_repositorio_por_clave(ref)
    if not item or not item["ruta"].exists():
        raise HTTPException(404, "No existe ese recurso")
    if descargar and _es_html(item["mime"], item["nombre_archivo"]):
        st = item["ruta"].stat()
        return _html_autocontenido(item["ruta"].read_bytes(),
                                   f"repo:{ref}:{int(st.st_mtime)}-{st.st_size}", item["nombre_archivo"])
    return FileResponse(item["ruta"], media_type=item["mime"], filename=item["nombre_archivo"],
                        content_disposition_type=disposicion,
                        headers={"Cache-Control": "private, no-cache"})


# ================= Documento integrador: link directo con PIN propio =================
# Pedido de SDN (2026-11-13): quienes reciben el documento integrador no
# tienen usuario de plataforma, así que entran por un enlace directo con un
# PIN propio (`INTEGRADOR_PIN`). El pase que deja abre SOLO este documento:
# no sirve para /entornos ni para Recursos, y deja de valer si cambia el PIN.
# Sin la variable, las dos rutas responden 404.
INTEGRADOR_ARCHIVO = Path("recursos") / "colm3na-integrador.html"
INTEGRADOR_COOKIE = "pase_integrador"
INTEGRADOR_DIAS = 7
_intentos_integrador: dict[str, list] = {}
# El documento es autocontenido: fuentes, imágenes, estilos y un script chico
# van adentro. Nada de afuera, ni formularios, ni marcos.
CSP_INTEGRADOR = ("default-src 'none'; img-src data:; font-src data:; "
                  "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                  "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def _integrador_pin() -> str:
    return (os.getenv("INTEGRADOR_PIN") or "").strip()


def _integrador_huella(pin: str) -> str:
    # Ata el pase al PIN vigente: cambiar el PIN invalida los pases ya dados.
    return hashlib.sha256(("integrador:" + pin).encode()).hexdigest()[:16]


def _integrador_pase_valido(request: Request, pin: str) -> bool:
    datos = auth.leer_paso(request.cookies.get(INTEGRADOR_COOKIE, ""), "integrador")
    return bool(datos) and secrets.compare_digest(str(datos.get("h", "")), _integrador_huella(pin))


@app.get("/documento-integrador", response_class=HTMLResponse)
def documento_integrador(request: Request, aviso: str = ""):
    pin = _integrador_pin()
    if not pin or not INTEGRADOR_ARCHIVO.exists():
        raise HTTPException(404)
    if not _integrador_pase_valido(request, pin):
        return templates.TemplateResponse("integrador_pin.html", {
            "request": request, "aviso": aviso if aviso in ("pin", "espera") else ""},
            headers={"Cache-Control": "no-store"})
    return FileResponse(INTEGRADOR_ARCHIVO, media_type="text/html; charset=utf-8", headers={
        "Cache-Control": "private, no-store",
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": CSP_INTEGRADOR,
    })


@app.post("/documento-integrador/pin")
def documento_integrador_pin(request: Request, pin: str = Form("")):
    vigente = _integrador_pin()
    if not vigente:
        raise HTTPException(404)
    if _login_bloqueado(request, _intentos_integrador):
        return RedirectResponse("/documento-integrador?aviso=espera", status_code=303)
    if not secrets.compare_digest((pin or "").strip().encode(), vigente.encode()):
        _login_fallo(request, _intentos_integrador)
        return RedirectResponse("/documento-integrador?aviso=pin", status_code=303)
    _login_ok(request, _intentos_integrador)
    token = auth.firmar_paso({"h": _integrador_huella(vigente)},
                             minutos=INTEGRADOR_DIAS * 24 * 60, proposito="integrador")
    resp = RedirectResponse("/documento-integrador", status_code=303)
    set_cookie_segura(resp, INTEGRADOR_COOKIE, token, max_age=INTEGRADOR_DIAS * 24 * 3600, samesite="strict")
    return resp


@app.get("/recursos/{ref}/miniatura")
def recursos_miniatura(ref: str, request: Request):
    """Detrás del mismo pase que la landing que la muestra."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    if ref.isdigit():
        r = db.recurso_miniatura(int(ref))
        if not r or not r.miniatura_datos:
            raise HTTPException(404, "Sin miniatura")
        return BinResponse(content=r.miniatura_datos, media_type=r.miniatura_mime or "image/jpeg",
                           headers={"Cache-Control": "private, max-age=86400"})
    item = recursos.del_repositorio_por_clave(ref)
    if not item or not item["miniatura"] or not item["miniatura"].exists():
        raise HTTPException(404, "Sin miniatura")
    # La URL lleva ?v= (recursos._sello), así que se puede cachear una hora
    # como /static/ (CLAUDE.md, "Todo lo que sale de /static/ va con sello").
    return FileResponse(item["miniatura"], headers={"Cache-Control": "public, max-age=3600"})


# =====================================================================
# Mesa de implementación: acceso (PLAN_IMPLEMENTACION.md, bloque 2; I1, I2, I4)
# =====================================================================
# Dos lados con dos puertas, un solo helper que dice quién es (`_actor_impl`):
#   - el EQUIPO de Colm3na entra con su usuario nominal de plataforma (la
#     misma sesión de /plataforma y /entornos) y puede cualquier proyecto;
#   - el SINDICATO entra por /implementacion/ingresar con un usuario propio de
#     la herramienta (mail + clave, ImplUsuario) y ve SOLO su proyecto.
# Existe donde existe /entornos (local y Pruebas): en Demo y producción todas
# las rutas contestan 404, igual que /fiesta (I3: la mesa vive en Pruebas).
# Las pantallas de tarjetas son del bloque 3; la del equipo, del bloque 5.
import implementacion
from typing import Annotated
from pydantic import AfterValidator
_intentos_impl: dict[str, dict] = {}          # freno por IP del login del sindicato (ver abajo)
_PROPOSITO_CAMBIO_CLAVE_IMPL = "cambio_clave_impl"
API_IMPL_EQUIPO = "/api/entornos/implementacion"
IMPL_LOGIN_VENTANA_S = int(os.getenv("IMPL_LOGIN_VENTANA_S", "600"))   # cuánto cuenta un fallo


def _impl_login_bloqueado(request: Request) -> bool:
    """Freno del login de la mesa: N fallos EN UNA VENTANA desde una IP y esa IP
    espera. A diferencia de `_login_ok` de los otros logins, un ingreso
    correcto NO borra el contador (QA-14): quien tiene una cuenta propia no
    puede intercalarla para tantear la clave de otra sin límite."""
    import time
    est = _intentos_impl.get(_ip_de(request))
    return bool(est) and est.get("hasta", 0.0) > time.time()


def _impl_login_fallo(request: Request) -> None:
    import time
    ahora = time.time()
    est = _intentos_impl.setdefault(_ip_de(request), {"fallos": [], "hasta": 0.0})
    est["fallos"] = [t for t in est["fallos"] if t > ahora - IMPL_LOGIN_VENTANA_S] + [ahora]
    if len(est["fallos"]) >= LOGIN_MAX_FALLOS:
        est["fallos"] = []
        est["hasta"] = ahora + LOGIN_ESPERA_SEGUNDOS
    if len(_intentos_impl) > 5000:      # que la tabla no crezca sin límite
        _intentos_impl.clear()


def _impl_id(n: int) -> int:
    """Un id de la ruta o de la query que no entra en int4 no existe: 404, nunca
    el 500 de Postgres (QA-05). Un solo lugar para todas las rutas de la mesa."""
    if not implementacion.id_valido(n):
        raise HTTPException(404, "No existe.")
    return n


IdImpl = Annotated[int, AfterValidator(_impl_id)]
IdImplOpt = Annotated[int | None, AfterValidator(lambda n: n if n is None else _impl_id(n))]


def _impl_equipo_de_sesion(request: Request, s):
    """El usuario de plataforma con sesión vigente, activo y sin la cuenta
    pendiente de clave o de datos -> Actor(EQUIPO); si no, None. UNA sola
    definición de «es del equipo»: la usan `_actor_impl` y la API del equipo."""
    ses = sesion_actual(request, "plataforma")
    if ses and ses.get("uid"):
        u = s.get(db.UsuarioPlataforma, ses["uid"])
        if u and u.activo and not (u.debe_cambiar_clave or u.debe_completar_datos):
            return implementacion.Actor(implementacion.EQUIPO, u.id, u.nombre or u.usuario)
    return None


def _actor_impl(request: Request, proyecto_id: int | None = None, s=None):
    """Quién hace el pedido en la mesa y sobre qué proyecto: `(Actor, proyecto_id)`.

    - Usuario de plataforma nominal con sesión vigente (activo y sin la cuenta
      pendiente de completar) -> `Actor(EQUIPO, id, nombre)`. Puede cualquier
      proyecto: con `proyecto_id` devuelve ese (404 si no existe); sin él
      devuelve `None` y la ruta decide.
    - Usuario del sindicato (cookie `sesion_implementacion`, activo, sin clave
      transitoria, proyecto activo) -> `Actor(SINDICATO, id, nombre)` y SOLO su
      proyecto: si piden otro id, 404 (nunca 403, no se confirma que exista).
      Sin `proyecto_id` devuelve el suyo.
    - Sin sesión válida: 401. En una navegación de página el handler global
      lo lleva a /implementacion/ingresar; en una llamada fetch queda el JSON.
    El equipo gana si el navegador trae las dos sesiones.

    Pasá `s` si ya tenés una sesión de base abierta (una sesión por request);
    sin ella abre la suya, así que llamalo ANTES de abrir `db.get_session()`."""
    def resolver(s):
        equipo = _impl_equipo_de_sesion(request, s)
        if equipo is not None:
            if proyecto_id is not None and not db.impl_proyecto(s, proyecto_id):
                raise HTTPException(404, "No existe.")
            return equipo, proyecto_id
        ses = sesion_actual(request, "implementacion")
        if ses and ses.get("uid"):
            iu = s.get(db.ImplUsuario, ses["uid"])
            if iu and iu.activo and not iu.debe_cambiar_clave and iu.proyecto_id == ses.get("sid"):
                p = db.impl_proyecto(s, iu.proyecto_id)
                if p and p.activo:
                    if proyecto_id is not None and proyecto_id != iu.proyecto_id:
                        raise HTTPException(404, "No existe.")
                    return implementacion.Actor(implementacion.SINDICATO, iu.id, iu.nombre), iu.proyecto_id
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")

    if s is not None:
        return resolver(s)
    with db.get_session() as s2:
        return resolver(s2)


def _abrir_sesion_impl(resp, usuario) -> None:
    set_cookie_segura(resp, COOKIE_IMPLEMENTACION,
                      auth.crear_sesion("implementacion", usuario.id, usuario.proyecto_id,
                                        ident=f"{usuario.id}:{usuario.proyecto_id}"))


def _pagina_clave_impl(request: Request, token: str, error: str = "", status: int = 200):
    d = auth.leer_paso(token, _PROPOSITO_CAMBIO_CLAVE_IMPL)
    vigente = bool(d and d.get("uid"))
    return templates.TemplateResponse("impl_cambiar_clave.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "token": token if vigente else "", "vencido": not vigente, "error": error,
        "clave_minima": implementacion.CLAVE_MINIMA}, status_code=status)


@app.get("/implementacion/ingresar", response_class=HTMLResponse)
def impl_ingresar_pagina(request: Request):
    _exigir_landing()
    return templates.TemplateResponse("impl_login.html", {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "error": request.query_params.get("error", "")})


@app.post("/implementacion/ingresar")
def impl_ingresar(request: Request, mail: str = Form(""), clave: str = Form("")):
    """Mail + clave. El mismo aviso exista o no el mail, esté activo o no."""
    _exigir_landing()
    if _impl_login_bloqueado(request):
        return RedirectResponse("/implementacion/ingresar?error=espera", status_code=303)
    mail, clave = implementacion.limpiar_texto(mail), implementacion.limpiar_texto(clave)
    with db.get_session() as s:
        u = db.impl_login(s, mail, clave)
        if not u:
            _impl_login_fallo(request)
            return RedirectResponse("/implementacion/ingresar?error=login", status_code=303)
        if u.debe_cambiar_clave:
            # Clave transitoria: no se abre la sesión hasta que elija la suya.
            token = auth.firmar_paso({"uid": u.id}, minutos=10, proposito=_PROPOSITO_CAMBIO_CLAVE_IMPL)
            return RedirectResponse(f"/implementacion/cambiar-clave?token={token}", status_code=303)
        resp = RedirectResponse("/implementacion", status_code=303)
        _abrir_sesion_impl(resp, u)
    return resp


@app.get("/implementacion/cambiar-clave", response_class=HTMLResponse)
def impl_cambiar_clave_pagina(request: Request, token: str = ""):
    _exigir_landing()
    return _pagina_clave_impl(request, implementacion.limpiar_texto(token))


@app.post("/implementacion/cambiar-clave")
def impl_cambiar_clave(request: Request, token: str = Form(""), clave_actual: str = Form(""),
                       clave: str = Form(""), clave2: str = Form("")):
    """Primer ingreso: reemplaza la transitoria y RECIÉN ahí abre la sesión. El
    usuario sale del token firmado, nunca de un campo; la transitoria se vuelve
    a verificar acá (el token solo no alcanza) y un intento errado cuenta para
    el freno."""
    _exigir_landing()
    token = implementacion.limpiar_texto(token)
    clave_actual, clave, clave2 = (implementacion.limpiar_texto(x) for x in (clave_actual, clave, clave2))
    if _impl_login_bloqueado(request):
        return _pagina_clave_impl(request, token,
                                  "Demasiados intentos seguidos. Esperá un minuto y volvé a intentar.", 429)
    d = auth.leer_paso(token, _PROPOSITO_CAMBIO_CLAVE_IMPL)
    if not d or not d.get("uid"):
        return _pagina_clave_impl(request, "")
    if clave != clave2:
        return _pagina_clave_impl(request, token, "Las dos claves no coinciden.", 400)
    if len(clave) < implementacion.CLAVE_MINIMA:
        return _pagina_clave_impl(
            request, token, f"La clave nueva tiene que tener al menos {implementacion.CLAVE_MINIMA} caracteres.", 400)
    if clave == clave_actual:
        return _pagina_clave_impl(request, token, "Elegí una clave distinta de la transitoria.", 400)
    with db.get_session() as s:
        u = s.get(db.ImplUsuario, d["uid"])
        proyecto = db.impl_proyecto(s, u.proyecto_id) if u else None
        if not u or not u.activo or not u.debe_cambiar_clave or not proyecto or not proyecto.activo:
            return _pagina_clave_impl(request, "")          # ya la cambió, o se dio de baja
        try:
            u = db.impl_usuario_cambiar_clave(s, u.id, clave_actual, clave)
        except implementacion.ErrorImpl as e:
            return _pagina_clave_impl(request, token, e.mensaje, 400)
        if u is None:
            _impl_login_fallo(request)
            return _pagina_clave_impl(request, token, "La clave transitoria no es correcta.", 400)
        resp = RedirectResponse("/implementacion", status_code=303)
        _abrir_sesion_impl(resp, u)
    return resp


@app.post("/implementacion/salir")
def impl_salir():
    _exigir_landing()
    resp = RedirectResponse("/implementacion/ingresar", status_code=303)
    resp.delete_cookie(COOKIE_IMPLEMENTACION)
    return resp


# ---------- Equipo: proyectos y usuarios del sindicato (API; la pantalla es el bloque 5) ----------
def _impl_equipo_api(request: Request):
    """Puerta de la API del equipo: la MISMA definición de «equipo» que la mesa
    (`_impl_equipo_de_sesion`: usuario de plataforma activo, sin clave ni datos
    pendientes). Ni el pase del PIN ni un usuario dado de baja la abren. 404
    en demo; 401 si hay sesión de plataforma pero ya no vale; 403 si no es del
    equipo (anónimo o usuario del sindicato). Devuelve el Actor para la traza."""
    _exigir_landing()
    with db.get_session() as s:
        actor = _impl_equipo_de_sesion(request, s)
    if actor is None:
        if sesion_actual(request, "plataforma"):
            raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
        raise HTTPException(403, "Es una herramienta del equipo de Colm3na.")
    return actor


def _impl_error(e: "implementacion.ErrorImpl"):
    estado = 409 if e.codigo == "mail_repetido" else 400
    return HTTPException(estado, e.mensaje)


def _impl_usuario_dict(u) -> dict:
    return {"id": u.id, "proyecto_id": u.proyecto_id, "nombre": u.nombre, "mail": u.mail,
            "activo": u.activo, "debe_cambiar_clave": u.debe_cambiar_clave, "creado": u.creado}


def _impl_proyecto_dict(p, usuarios: int = 0, n_hitos: int = 0) -> dict:
    return {"id": p.id, "nombre": p.nombre, "sindicato_id": p.sindicato_id, "activo": p.activo,
            "creado": p.creado, "usuarios": usuarios, "n_hitos": n_hitos, "tiene_hitos": n_hitos > 0}


@app.get(API_IMPL_EQUIPO + "/proyectos")
def api_impl_proyectos(request: Request):
    _impl_equipo_api(request)
    with db.get_session() as s:
        cuentan = dict(s.exec(select(db.ImplUsuario.proyecto_id, db.func.count())
                              .group_by(db.ImplUsuario.proyecto_id)).all())
        hitos = dict(s.exec(select(db.ImplHito.proyecto_id, db.func.count())
                            .group_by(db.ImplHito.proyecto_id)).all())
        return {"proyectos": [_impl_proyecto_dict(p, int(cuentan.get(p.id, 0)), int(hitos.get(p.id, 0)))
                              for p in db.impl_proyectos(s)]}


@app.post(API_IMPL_EQUIPO + "/proyectos")
def api_impl_proyecto_crear(request: Request, datos: dict = Body(...)):
    actor = _impl_equipo_api(request)
    sindicato_id = datos.get("sindicato_id")
    with db.get_session() as s:
        if sindicato_id not in (None, ""):
            try:
                sindicato_id = int(sindicato_id)
            except (TypeError, ValueError):
                raise HTTPException(400, "El sindicato no es válido.")
            if not implementacion.id_valido(sindicato_id):
                raise HTTPException(400, "El sindicato no existe.")
            if not s.get(db.Sindicato, sindicato_id):
                raise HTTPException(400, "El sindicato no existe.")
        else:
            sindicato_id = None
        try:
            p = db.impl_crear_proyecto(s, str(datos.get("nombre", "")), actor, sindicato_id=sindicato_id)
        except implementacion.ErrorImpl as e:
            raise _impl_error(e)
        return {"ok": True, "proyecto": _impl_proyecto_dict(p)}


@app.get(API_IMPL_EQUIPO + "/proyectos/{proyecto_id}/usuarios")
def api_impl_usuarios(request: Request, proyecto_id: IdImpl):
    _impl_equipo_api(request)
    with db.get_session() as s:
        if not db.impl_proyecto(s, proyecto_id):
            raise HTTPException(404, "No existe.")
        return {"usuarios": [_impl_usuario_dict(u) for u in db.impl_usuarios(s, proyecto_id)]}


@app.post(API_IMPL_EQUIPO + "/proyectos/{proyecto_id}/usuarios")
def api_impl_usuario_alta(request: Request, proyecto_id: IdImpl, datos: dict = Body(...)):
    """Alta de un usuario del sindicato: nombre, mail y una clave inicial
    transitoria que el equipo le pasa por fuera de la app."""
    actor = _impl_equipo_api(request)
    with db.get_session() as s:
        if not db.impl_proyecto(s, proyecto_id):
            raise HTTPException(404, "No existe.")
        try:
            u = db.impl_usuario_alta(s, proyecto_id, str(datos.get("nombre", "")), str(datos.get("mail", "")),
                                     str(datos.get("clave_inicial", "")), actor)
        except implementacion.ErrorImpl as e:
            raise _impl_error(e)
        return {"ok": True, "usuario": _impl_usuario_dict(u)}


@app.post(API_IMPL_EQUIPO + "/proyectos/{proyecto_id}/usuarios/{usuario_id}/restablecer-clave")
def api_impl_usuario_restablecer(request: Request, proyecto_id: IdImpl, usuario_id: IdImpl):
    """Clave transitoria al azar: se muestra UNA vez y obliga a elegir otra."""
    actor = _impl_equipo_api(request)
    with db.get_session() as s:
        res = db.impl_usuario_restablecer(s, proyecto_id, usuario_id, actor)
        if res is None:
            raise HTTPException(404, "No existe.")
        u, clave = res
        return JSONResponse({"ok": True, "clave": clave, "usuario": _impl_usuario_dict(u)},
                            headers={"Cache-Control": "no-store"})


@app.post(API_IMPL_EQUIPO + "/proyectos/{proyecto_id}/usuarios/{usuario_id}/estado")
def api_impl_usuario_estado(request: Request, proyecto_id: IdImpl, usuario_id: IdImpl, datos: dict = Body(...)):
    actor = _impl_equipo_api(request)
    with db.get_session() as s:
        u = db.impl_usuario_activar(s, proyecto_id, usuario_id, bool(datos.get("activo")), actor)
        if u is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True, "usuario": _impl_usuario_dict(u)}


# ---------- XSII, Implementación inteligente: bloque 1 (docs/xsii/API.md) ----------
# Solo el equipo (la misma definición que la Mesa), por proyecto de la Mesa, 404 en
# demo. Una sola sesión de base por request: la puerta se resuelve ANTES de abrirla
# (como `_impl_equipo_api`) y todo lo demás pasa por la sesión de la ruta. Lo que
# arma el JSON y las reglas de cada decisión viven en `xsii/proyectos/colm3na/vista.py`.
from xsii.proyectos.colm3na import vista as xsii_vista
# Bloque 2: «Preguntame» y reclamar un dato (docs/xsii/API.md, sección final).
from xsii import asistente as xsii_asistente
from xsii.proyectos.colm3na import herramientas as xsii_herr
import extractor as _extractor_xsii

API_XSII = "/api/entornos/xsii"
XSII_TARJETA_MAX = 20


def _xsii_equipo(request: Request):
    """Dependencia: el Actor del equipo, o 404 (demo) / 401 / 403."""
    return _impl_equipo_api(request)


async def _xsii_cuerpo(request: Request) -> dict:
    """Dependencia: el cuerpo JSON, que tiene que ser un objeto (si no, 400) y
    llegar como `application/json`, como en la Mesa."""
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise HTTPException(400, "El cuerpo tiene que ser un objeto JSON.")
    try:
        datos = await request.json()
    except Exception:       # noqa: BLE001 - JSON roto, vacío o con bytes inválidos
        raise HTTPException(400, "El cuerpo tiene que ser un objeto JSON.")
    if not isinstance(datos, dict):
        raise HTTPException(400, "El cuerpo tiene que ser un objeto JSON.")
    return datos


def _xsii_contexto(s, pid: int):
    try:
        return xsii_vista.Contexto(s, pid)
    except LookupError:
        raise HTTPException(404, "No existe.")


def _xsii_tarea(codigo: str) -> str:
    codigo = (codigo or "").strip().upper()
    if codigo not in xsii_vista.POR_CODIGO:
        raise HTTPException(404, "No existe la tarea.")
    return codigo


def _xsii_insumo(clave: str) -> str:
    if clave not in xsii_vista.INSUMOS:
        raise HTTPException(404, "No existe ese dato o archivo del sindicato.")
    return clave


def _xsii_texto(valor, campo: str) -> str:
    """Un texto del cuerpo: ausente es vacío; algo que no es texto, 400."""
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise HTTPException(400, f"{campo} tiene que ser un texto.")
    return valor


@app.get(API_XSII + "/proyectos")
def api_xsii_proyectos(actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        return xsii_vista.proyectos_json(s)


@app.get(API_XSII + "/p/{pid}/tablero")
def api_xsii_tablero(pid: IdImpl, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        salida = xsii_vista.tablero_json(s, _xsii_contexto(s, pid))
    disponible, simulado = xsii_asistente.estado()
    salida["preguntame"] = xsii_herr.preguntame_json("No hay clave de la API configurada.", disponible, simulado)
    return salida


@app.get(API_XSII + "/p/{pid}/tarea/{codigo}")
def api_xsii_tarea(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        codigo = _xsii_tarea(codigo)
        if not ctx.disponible:
            raise HTTPException(409, ctx.motivo_no_disponible)
        return xsii_vista.ficha_json(s, ctx, codigo)


def _xsii_responder_tarea(s, pid: int, codigo: str) -> dict:
    """Después de escribir: el tablero se calcula de nuevo (fresco) y se devuelve la tarea."""
    ctx = _xsii_contexto(s, pid)
    return {"ok": True, "tarea": xsii_vista.tarea_json(ctx, codigo),
            "resumen": xsii_vista.consulta.resumen(ctx.tb)}


@app.post(API_XSII + "/p/{pid}/tarea/{codigo}/decision")
def api_xsii_decision(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo),
                      datos: dict = Depends(_xsii_cuerpo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        codigo = _xsii_tarea(codigo)
        try:
            xsii_vista.decidir(s, ctx, actor, codigo, _xsii_texto(datos.get("tipo"), "El tipo"),
                               _xsii_texto(datos.get("motivo"), "El motivo"))
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return _xsii_responder_tarea(s, pid, codigo)


@app.post(API_XSII + "/p/{pid}/tarea/{codigo}/decision/deshacer")
def api_xsii_decision_deshacer(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo),
                               datos: dict = Depends(_xsii_cuerpo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        codigo = _xsii_tarea(codigo)
        try:
            xsii_vista.deshacer(s, ctx, actor, codigo, _xsii_texto(datos.get("tipo"), "El tipo"),
                                _xsii_texto(datos.get("motivo"), "El motivo"))
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return _xsii_responder_tarea(s, pid, codigo)


@app.post(API_XSII + "/p/{pid}/tarea/{codigo}/reverificar")
def api_xsii_reverificar(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo),
                         datos: dict = Depends(_xsii_cuerpo)):
    """Corre el control de la tarea otra vez, ahora, y deja constancia. No cambia decisiones."""
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        codigo = _xsii_tarea(codigo)
        antes = datos.get("antes")
        try:
            r = xsii_vista.reverificar(s, ctx, actor, codigo, antes if isinstance(antes, str) else None)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        salida = _xsii_responder_tarea(s, pid, codigo)
        salida["reverificacion"] = r
        return salida


@app.post(API_XSII + "/p/{pid}/insumo/{clave}")
def api_xsii_insumo(pid: IdImpl, clave: str, actor=Depends(_xsii_equipo),
                    datos: dict = Depends(_xsii_cuerpo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        tarjeta = datos.get("tarjeta")
        if tarjeta is not None and (isinstance(tarjeta, bool) or not isinstance(tarjeta, (str, int))):
            raise HTTPException(400, "La tarjeta tiene que ser un código o un número.")
        if tarjeta is not None:
            tarjeta = implementacion.limpiar_texto(tarjeta)
            if len(tarjeta) > XSII_TARJETA_MAX:      # nada que buscar: ningún código ni id llega a tanto
                raise HTTPException(400, "No encontré esa tarjeta en la Mesa de este proyecto.")
        try:
            xsii_vista.registrar_insumo(s, ctx, actor, clave, _xsii_texto(datos.get("estado"), "El estado"),
                                        tarjeta, _xsii_texto(datos.get("nota"), "La nota"))
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        ctx = _xsii_contexto(s, pid)
        return {"ok": True, "insumo": xsii_vista.insumo_json(ctx, clave)}


@app.post(API_XSII + "/p/{pid}/insumo/{clave}/retirar")
def api_xsii_insumo_retirar(pid: IdImpl, clave: str, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        try:
            xsii_vista.retirar_insumo(s, ctx, actor, clave)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        ctx = _xsii_contexto(s, pid)
        return {"ok": True, "insumo": xsii_vista.insumo_json(ctx, clave)}


@app.get(API_XSII + "/p/{pid}/movimientos")
def api_xsii_movimientos(pid: IdImpl, codigo: str = "", limite: str = "50", actor=Depends(_xsii_equipo)):
    try:
        limite = int(limite)
    except ValueError:
        raise HTTPException(400, "El límite tiene que ser un número.")
    limite = max(1, min(limite, 200))
    codigo = implementacion.limpiar_texto(codigo).upper()[:20]
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        if codigo and codigo not in xsii_vista.POR_CODIGO:
            return {"movimientos": []}        # no es una tarea del catálogo: nada que mostrar
        return xsii_vista.movimientos_json(s, ctx, codigo, limite)


# ----- Bloque 3: tareas asistidas, «Cargar desde la planilla» (docs/xsii/API.md) -----
# Multipart: la puerta se resuelve ANTES de leer el cuerpo (la dependencia corre
# primero y estas rutas no declaran `File`/`Form`), y el formulario se lee con
# `_impl_formulario` (mismo `request`, con tope de bytes, como la Mesa). Las
# planillas son CSV, no imágenes: no pasan por `imagenes.achicar`.
XSII_DEJAR_AFUERA_MAX = 1000


def _xsii_campo_json(valor, tipo, defecto, nombre: str):
    """Un campo del formulario que viaja como JSON: ausente es el `defecto`."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return defecto
    if not isinstance(valor, str):
        raise HTTPException(400, f"{nombre} no es válido.")
    import json
    try:
        dato = json.loads(valor)
    except ValueError:
        raise HTTPException(400, f"{nombre} no es válido.")
    if not isinstance(dato, tipo):
        raise HTTPException(400, f"{nombre} no es válido.")
    return dato


def _xsii_id_opcional(valor, nombre: str):
    """Un id de la Mesa que llega como campo: ausente es None; algo que no es un
    número entero válido, 400."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, bool) or not isinstance(valor, (str, int)):
        raise HTTPException(400, f"{nombre} no es válido.")
    texto = str(valor).strip()
    if not (texto.isascii() and texto.isdigit() and len(texto) <= 10 and implementacion.id_valido(int(texto))):
        raise HTTPException(400, f"{nombre} no es válido.")
    return int(texto)


async def _xsii_planilla(request: Request) -> dict:
    """El formulario de una carga asistida: `contenido` (el archivo o el texto
    pegado, en bytes), `opciones`, `huella` y `dejar_afuera`."""
    try:
        form = await _impl_formulario(request)
    except implementacion.ErrorImpl as e:
        raise HTTPException(400, e.mensaje)
    try:
        contenido = b""
        archivo = form.get("archivo")
        if archivo is not None and hasattr(archivo, "read"):
            contenido = await archivo.read()
        if not contenido.strip():
            texto = form.get("texto")
            contenido = texto.encode("utf-8") if isinstance(texto, str) else b""
        opciones = _xsii_campo_json(form.get("opciones"), dict, {}, "Las opciones")
        afuera = _xsii_campo_json(form.get("dejar_afuera"), list, [], "La lista de líneas que quedan afuera")
        if len(afuera) > XSII_DEJAR_AFUERA_MAX or any(isinstance(x, bool) or not isinstance(x, int) for x in afuera):
            raise HTTPException(400, "La lista de líneas que quedan afuera no es válida.")
        huella = form.get("huella")
        archivo_mesa = _xsii_id_opcional(form.get("archivo_mesa"), "El archivo de la Mesa")
        if archivo_mesa is not None and contenido.strip():
            raise HTTPException(400, "Mandá el archivo de la Mesa o una planilla, no las dos cosas.")
        return {"contenido": contenido, "opciones": opciones, "dejar_afuera": afuera, "archivo_mesa": archivo_mesa,
                "huella": huella.strip() if isinstance(huella, str) else ""}
    finally:
        await form.close()


@app.get(API_XSII + "/p/{pid}/tarea/{codigo}/asistida")
def api_xsii_asistida(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        codigo = _xsii_tarea(codigo)
        try:
            return xsii_vista.asistida_json(ctx, codigo, s)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)


@app.get(API_XSII + "/p/{pid}/tarea/{codigo}/asistida/modelo.csv")
def api_xsii_asistida_modelo(pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo)):
    codigo = _xsii_tarea(codigo)
    modulo = xsii_vista.ASISTIDAS.get(codigo)
    if modulo is None or xsii_vista.entrada_de(codigo) != "planilla":
        raise HTTPException(404, "Esta tarea no tiene carga desde planilla.")
    with db.get_session() as s:
        if db.impl_proyecto(s, pid) is None:
            raise HTTPException(404, "No existe.")
    return BinResponse(content=modulo.modelo_csv().encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{modulo.NOMBRE_ARCHIVO}"'})


@app.post(API_XSII + "/p/{pid}/tarea/{codigo}/asistida/ensayo")
async def api_xsii_asistida_ensayo(request: Request, pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo)):
    codigo = _xsii_tarea(codigo)
    if xsii_vista.entrada_de(codigo) == "recibos":
        return await _xsii_ensayo_recibos(request, pid, codigo, actor)
    pedido = await _xsii_planilla(request)

    def _trabajo():
        with db.get_session() as s:
            ctx = _xsii_contexto(s, pid)
            try:
                contenido = pedido["contenido"]
                if pedido["archivo_mesa"] is not None:
                    contenido = xsii_vista.leer_archivo_de_mesa(s, ctx, actor, codigo, pedido["archivo_mesa"])
                return xsii_vista.asistida_ensayar(s, ctx, codigo, contenido, pedido["opciones"])
            except db.XsiiError as e:
                raise HTTPException(e.estado, e.mensaje)
    return await run_in_threadpool(_trabajo)


@app.post(API_XSII + "/p/{pid}/tarea/{codigo}/asistida/carga")
async def api_xsii_asistida_carga(request: Request, pid: IdImpl, codigo: str, actor=Depends(_xsii_equipo)):
    codigo = _xsii_tarea(codigo)
    if xsii_vista.entrada_de(codigo) == "recibos":
        return await _xsii_carga_recibos(request, pid, codigo, actor)
    pedido = await _xsii_planilla(request)

    def _trabajo():
        with db.get_session() as s:
            antes = _xsii_contexto(s, pid)
            try:
                contenido = pedido["contenido"]
                if pedido["archivo_mesa"] is not None:
                    contenido = xsii_vista.leer_archivo_de_mesa(s, antes, actor, codigo, pedido["archivo_mesa"])
                carga = xsii_vista.asistida_cargar(s, antes, actor, codigo, contenido, pedido["opciones"],
                                                   pedido["huella"], pedido["dejar_afuera"])
                s.commit()                    # todo o nada: la planilla, el movimiento y el insumo
            except db.XsiiError as e:
                s.rollback()
                raise HTTPException(e.estado, e.mensaje)
            except Exception:
                s.rollback()
                raise
            despues = _xsii_contexto(s, pid)
            return {"ok": True, **xsii_vista.asistida_resultado(antes, despues, codigo, carga)}
    return await run_in_threadpool(_trabajo)


# ----- Bloque 4b: asistida con recibos de muestra (REC-04, docs/xsii/API.md) -----
# El ensayo lee UN recibo por pedido (multipart con `archivo`) y propone; la carga
# recibe por JSON lo que la persona revisó. La IA corre SIN sesión de base abierta.
# Tope de lecturas por usuario y por hora, en memoria del proceso como `XSII_IA_TOPE`.
XSII_RECIBOS_TOPE_DEFECTO = 120
_xsii_recibos_marcas: dict = {}
_xsii_recibos_candado = threading.Lock()
_XSII_EXTENSIONES_RECIBO = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                            "png": "image/png", "webp": "image/webp"}


def _xsii_recibos_tope() -> int:
    try:
        return max(1, int(os.getenv("XSII_RECIBOS_TOPE", XSII_RECIBOS_TOPE_DEFECTO)))
    except ValueError:
        return XSII_RECIBOS_TOPE_DEFECTO


def _xsii_recibos_frenar(actor) -> None:
    """Cuenta una lectura o levanta 429 con cuándo se puede volver a leer."""
    import time
    ahora = time.time()
    with _xsii_recibos_candado:
        marcas = [m for m in _xsii_recibos_marcas.get(actor.id, []) if ahora - m < XSII_IA_VENTANA_S]
        if len(marcas) >= _xsii_recibos_tope():
            minutos = max(1, int((XSII_IA_VENTANA_S - (ahora - marcas[0]) + 59) // 60))
            _xsii_recibos_marcas[actor.id] = marcas
            raise HTTPException(429, f"Leíste muchos recibos seguidos. Podés seguir en {minutos} "
                                     f"{'minuto' if minutos == 1 else 'minutos'}.")
        marcas.append(ahora)
        _xsii_recibos_marcas[actor.id] = marcas
        if len(_xsii_recibos_marcas) > 5000:          # que la tabla no crezca sin límite
            for uid in [u for u, m in _xsii_recibos_marcas.items()
                        if u != actor.id and all(ahora - x >= XSII_IA_VENTANA_S for x in m)]:
                _xsii_recibos_marcas.pop(uid, None)


async def _xsii_ensayo_recibos(request: Request, pid: int, codigo: str, actor):
    # La tarea tiene que poder leer recibos ANTES de recibir el archivo. La sesión se
    # cierra enseguida: lo que sigue (IA) puede tardar decenas de segundos.
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        try:
            modulo, sid = xsii_vista.asistida_recibos_preparar(ctx, codigo)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
    try:
        form = await _impl_formulario(request)
    except implementacion.ErrorImpl as e:
        raise HTTPException(400, e.mensaje)
    try:
        archivo = form.get("archivo")
        if archivo is None or not hasattr(archivo, "read"):
            raise HTTPException(400, "Falta el recibo: mandá un archivo en el campo «archivo».")
        contenido = await archivo.read()
        nombre = getattr(archivo, "filename", "") or ""
    finally:
        await form.close()
    if not contenido:
        raise HTTPException(400, "El archivo está vacío.")
    if len(contenido) > modulo.TOPE_MB * 1024 * 1024:
        raise HTTPException(400, f"El recibo pesa más de {modulo.TOPE_MB} MB: sacale una foto más liviana.")
    extension = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    if not re.fullmatch(r"[a-z0-9]{1,5}", extension):         # "recibo ago. 2026" no tiene extensión
        extension = ""
    if extension:                                              # con extensión manda ella, no el content-type
        tipo = _XSII_EXTENSIONES_RECIBO.get(extension, "")
    else:
        tipo = archivo.content_type if archivo.content_type in _XSII_EXTENSIONES_RECIBO.values() else ""
    if not tipo:
        raise HTTPException(400, "El formato del recibo no sirve: tiene que ser PDF, JPG, PNG o WEBP.")
    _xsii_recibos_frenar(actor)                       # recién acá se gasta, justo antes de leer
    conceptos_actuales = db.conceptos_como_dicts(sid)
    try:
        recibo, error = await _leer_recibo_de_muestra(contenido, tipo, _conocidos_de_muestra(sid), sid)
    except ErrorApp as e:                             # imagen imposible de abrir: no es un error del pedido
        if e.codigo not in ("E-IMAGEN-01", "E-IMAGEN-02"):
            raise
        recibo, error = None, e
    if error is not None:
        motivo = (str(error.detail) if isinstance(error, ErrorApp)
                  else "No pude leer el recibo. Probá con otro archivo o con una foto más nítida.")
        return modulo.armar_ensayo(conceptos_actuales, None, nombre, motivo)
    # Comparar por parecido es CPU: en un hilo, y sobre lo que la IA devolvió ya acotado.
    return await run_in_threadpool(modulo.armar_ensayo, conceptos_actuales, recibo, nombre)


async def _xsii_carga_recibos(request: Request, pid: int, codigo: str, actor):
    datos = await _xsii_cuerpo(request)

    def _trabajo():
        with db.get_session() as s:
            antes = _xsii_contexto(s, pid)
            try:
                carga = xsii_vista.asistida_recibos_cargar(s, antes, actor, codigo, datos)
                s.commit()                    # todo o nada: los conceptos y el movimiento
            except db.XsiiError as e:
                s.rollback()
                detalle = getattr(e, "detalle", None)
                if detalle:
                    return JSONResponse({"detail": e.mensaje, "detalle": detalle}, status_code=e.estado)
                raise HTTPException(e.estado, e.mensaje)
            except Exception:
                s.rollback()
                raise
            despues = _xsii_contexto(s, pid)
            return {"ok": True, **xsii_vista.asistida_resultado(antes, despues, codigo, carga)}
    return await run_in_threadpool(_trabajo)


# ----- Bloque 2: «Preguntame» (la IA lee, nunca escribe) -----
# Tope de consultas por usuario y por hora, en memoria del proceso como los demás
# frenos de la casa (con varios workers es por proceso). La consulta puede tardar
# decenas de segundos: la IA corre SIN sesión de base abierta (el tablero se arma
# antes, la sesión se cierra y las herramientas leen de memoria), y el registro de
# `UsoIA` se hace después con una sesión nueva.
XSII_IA_TOPE_DEFECTO = 40
XSII_IA_VENTANA_S = 3600
_xsii_ia_marcas: dict = {}
_xsii_ia_candado = threading.Lock()


def _xsii_ia_tope() -> int:
    try:
        return max(1, int(os.getenv("XSII_IA_TOPE", XSII_IA_TOPE_DEFECTO)))
    except ValueError:
        return XSII_IA_TOPE_DEFECTO


def _xsii_ia_marcas_de(actor_id, ahora) -> list:
    """Las marcas vigentes (de la última hora) de un usuario; purga las vencidas de la tabla."""
    marcas = [m for m in _xsii_ia_marcas.get(actor_id, []) if ahora - m < XSII_IA_VENTANA_S]
    if marcas:
        _xsii_ia_marcas[actor_id] = marcas
    else:
        _xsii_ia_marcas.pop(actor_id, None)
    return marcas


def _xsii_ia_tope_agotado(marcas, ahora) -> None:
    if len(marcas) >= _xsii_ia_tope():
        minutos = max(1, int((XSII_IA_VENTANA_S - (ahora - marcas[0]) + 59) // 60))
        raise HTTPException(429, f"Hiciste muchas preguntas seguidas. Podés volver a preguntar en {minutos} "
                                 f"{'minuto' if minutos == 1 else 'minutos'}.")


def _xsii_ia_mirar(actor) -> None:
    """Levanta 429 si el tope está agotado, SIN gastarlo: se mira antes de armar el tablero."""
    import time
    ahora = time.time()
    with _xsii_ia_candado:
        _xsii_ia_tope_agotado(_xsii_ia_marcas_de(actor.id, ahora), ahora)


def _xsii_ia_frenar(actor) -> None:
    """Cuenta esta consulta o levanta 429 con cuándo se puede volver a preguntar."""
    import time
    ahora = time.time()
    with _xsii_ia_candado:
        marcas = _xsii_ia_marcas_de(actor.id, ahora)
        _xsii_ia_tope_agotado(marcas, ahora)
        marcas.append(ahora)
        _xsii_ia_marcas[actor.id] = marcas
        if len(_xsii_ia_marcas) > 5000:        # que la tabla no crezca sin límite
            for uid in list(_xsii_ia_marcas):  # primero se purgan las marcas vencidas (más de una hora)
                _xsii_ia_marcas_de(uid, ahora)
            if len(_xsii_ia_marcas) > 5000:    # aun así: se van las de actividad más vieja, nunca quien está al tope
                al_tope = _xsii_ia_tope()
                viejas = sorted((u for u, m in _xsii_ia_marcas.items() if u != actor.id and len(m) < al_tope),
                                key=lambda u: max(_xsii_ia_marcas[u]))
                for uid in viejas[:len(_xsii_ia_marcas) - 5000]:
                    _xsii_ia_marcas.pop(uid, None)


@app.post(API_XSII + "/p/{pid}/preguntar")
def api_xsii_preguntar(pid: IdImpl, actor=Depends(_xsii_equipo), datos: dict = Depends(_xsii_cuerpo)):
    punto = _xsii_texto(datos.get("punto"), "El punto")
    if punto not in xsii_asistente.PUNTOS:
        raise HTTPException(400, "El punto tiene que ser recomendada, tarea o mapa.")
    try:
        pregunta = xsii_asistente.normalizar_pregunta(datos.get("pregunta"))
    except xsii_asistente.PreguntaInvalida as e:
        raise HTTPException(400, str(e))
    codigo = ""
    if punto != "recomendada":
        codigo = _xsii_tarea(_xsii_texto(datos.get("codigo"), "El código"))
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        if not ctx.disponible:
            raise HTTPException(409, ctx.motivo_no_disponible)
        disponible, _simulado = xsii_asistente.estado()
        if not disponible:
            raise HTTPException(409, "No hay clave de la API configurada.")
        _xsii_ia_mirar(actor)                  # con el tope agotado no se arma el tablero (no lo gasta)
        inst = xsii_herr.Instantanea.armar(s, ctx)
        sindicato_id = ctx.sindicato_id
    # La sesión ya se cerró: lo que sigue puede tardar sin retener una conexión del pool.
    _xsii_ia_frenar(actor)                     # recién acá se gasta, justo antes de llamar al modelo
    modelo = db.modelo_ia("xsii")
    r = xsii_asistente.consultar(
        modelo=modelo, sistema=xsii_herr.SISTEMA, punto=punto, codigo=codigo, pregunta=pregunta,
        herramientas=xsii_herr.herramientas(inst), codigos_validos=xsii_herr.CODIGOS,
        simular=functools.partial(xsii_herr.simular, inst=inst), opciones=_extractor_xsii._opciones(modelo))
    uso = r.get("uso")
    if uso:                                   # también si terminó en texto fijo o error: ya se pagó
        try:
            db.registrar_uso_ia(sindicato_id, "", "herramienta", uso["modelo"], uso["tokens_entrada"],
                                uso["tokens_salida"], uso.get("duracion_ms", 0), uso.get("tokens_cache_lectura", 0),
                                uso.get("tokens_cache_escritura", 0))
        except Exception as e:                # noqa: BLE001
            print(f"[xsii-ia] no se registró el uso de IA: {type(e).__name__}: {e}")
    return {"resultado": r["resultado"], "texto": r["texto"], "codigos": r["codigos"],
            "propuesta": r["propuesta"], "simulado": r["simulado"]}


# ----- Bloque 2: reclamar un dato en la Mesa -----
@app.get(API_XSII + "/p/{pid}/insumo/{clave}/reclamo")
def api_xsii_reclamo_borrador(pid: IdImpl, clave: str, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        reg = ctx.insumos.get(clave)
        if reg is not None and reg.estado == "recibido":
            raise HTTPException(409, "Este dato o archivo del sindicato ya figura como recibido: no hay nada que pedir.")
        return xsii_herr.borrador_reclamo(ctx, clave)


@app.post(API_XSII + "/p/{pid}/insumo/{clave}/reclamo")
def api_xsii_reclamo(request: Request, pid: IdImpl, clave: str, actor=Depends(_xsii_equipo),
                     datos: dict = Depends(_xsii_cuerpo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        titulo, texto = _xsii_texto(datos.get("titulo"), "El título"), _xsii_texto(datos.get("texto"), "El texto")
        try:
            tarjeta, modo, _insumo = db.xsii_reclamar_insumo(
                s, pid, actor, clave, xsii_vista.INSUMOS[clave]["nombre"], titulo, texto)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        except _IntegrityErrorXsii:            # un choque de único nunca llega como 500
            s.rollback()
            raise HTTPException(409, "Otro pedido se cruzó con este. Probá de nuevo.")
        aviso = None
        try:
            if tarjeta.lado_que_espera and tarjeta.lado_que_espera != actor.lado:
                aviso = _impl_preparar_aviso(s, request, pid, tarjeta, tarjeta.lado_que_espera,
                                             "nueva" if modo == "nueva" else "respuesta")
        except Exception:                      # noqa: BLE001 - el mail nunca rompe el reclamo
            logging.getLogger(__name__).warning("xsii: no se pudo preparar el aviso por mail")
        ctx = _xsii_contexto(s, pid)
        salida = {"ok": True, "modo": modo, "insumo": xsii_vista.insumo_json(ctx, clave),
                  "tarjeta": xsii_vista._tarjeta_json(ctx, tarjeta.id)}
    try:
        _impl_enviar_aviso(aviso)
    except Exception:                          # noqa: BLE001
        logging.getLogger(__name__).warning("xsii: el aviso por mail falló")
    return salida


# ----- Bloque 5: vuelta a la Mesa (hitos propuestos y archivos de los insumos, docs/xsii/API.md) -----
async def _xsii_cuerpo_opcional(request: Request) -> dict:
    """Como `_xsii_cuerpo`, pero un cuerpo vacío es un objeto vacío."""
    if not (await request.body()).strip():
        return {}
    return await _xsii_cuerpo(request)


def _xsii_codigo_de_tarea(valor) -> str:
    """El código de tarea del cuerpo: si no es del catálogo, 400."""
    codigo = _xsii_texto(valor, "El código").strip().upper()
    if codigo not in xsii_vista.POR_CODIGO:
        raise HTTPException(400, "No existe esa tarea del catálogo.")
    return codigo


@app.get(API_XSII + "/p/{pid}/hitos")
def api_xsii_hitos(pid: IdImpl, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        return xsii_vista.hitos_json(_xsii_contexto(s, pid))


@app.post(API_XSII + "/p/{pid}/hitos/sugerencias/aceptar")
def api_xsii_hitos_aceptar(pid: IdImpl, actor=Depends(_xsii_equipo), datos: dict = Depends(_xsii_cuerpo_opcional)):
    hitos = datos.get("hitos")
    if hitos is not None:
        if (not isinstance(hitos, list) or len(hitos) > 1000
                or any(isinstance(h, bool) or not isinstance(h, int) or not implementacion.id_valido(h) for h in hitos)):
            raise HTTPException(400, "La lista de hitos no es válida.")
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        try:
            n = xsii_vista.aceptar_sugerencias(s, ctx, actor, hitos or None)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return {"ok": True, "enlazados": n}


@app.post(API_XSII + "/p/{pid}/hitos/{hid}/enlace")
def api_xsii_hito_enlazar(pid: IdImpl, hid: IdImpl, actor=Depends(_xsii_equipo), datos: dict = Depends(_xsii_cuerpo)):
    codigo = _xsii_codigo_de_tarea(datos.get("codigo"))
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        try:
            xsii_vista.enlazar_hito(s, ctx, actor, hid, codigo)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return {"ok": True, "hito": xsii_vista.hitos_mod.hito_json(_xsii_contexto(s, pid), hid)}


@app.post(API_XSII + "/p/{pid}/hitos/{hid}/enlace/retirar")
def api_xsii_hito_desenlazar(pid: IdImpl, hid: IdImpl, actor=Depends(_xsii_equipo),
                             datos: dict = Depends(_xsii_cuerpo)):
    codigo = _xsii_codigo_de_tarea(datos.get("codigo"))
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        try:
            xsii_vista.desenlazar_hito(s, ctx, actor, hid, codigo)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return {"ok": True, "hito": xsii_vista.hitos_mod.hito_json(_xsii_contexto(s, pid), hid)}


@app.post(API_XSII + "/p/{pid}/hitos/{hid}/marcar")
def api_xsii_hito_marcar(pid: IdImpl, hid: IdImpl, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        try:
            xsii_vista.marcar_hito(s, ctx, actor, hid)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        return {"ok": True, "hito": xsii_vista.hitos_mod.hito_json(_xsii_contexto(s, pid), hid)}


@app.get(API_XSII + "/p/{pid}/insumo/{clave}/archivos")
def api_xsii_insumo_archivos(pid: IdImpl, clave: str, actor=Depends(_xsii_equipo)):
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        return xsii_vista.archivos_de_insumo_json(s, ctx, clave)


@app.post(API_XSII + "/p/{pid}/insumo/{clave}/archivo")
def api_xsii_insumo_archivo(pid: IdImpl, clave: str, actor=Depends(_xsii_equipo), datos: dict = Depends(_xsii_cuerpo)):
    archivo_id = _xsii_id_opcional(datos.get("archivo_id"), "El archivo")
    if archivo_id is None:
        raise HTTPException(400, "Falta el archivo.")
    with db.get_session() as s:
        ctx = _xsii_contexto(s, pid)
        clave = _xsii_insumo(clave)
        try:
            xsii_vista.fijar_archivo(s, ctx, actor, clave, archivo_id)
        except db.XsiiError as e:
            raise HTTPException(e.estado, e.mensaje)
        ctx = _xsii_contexto(s, pid)
        return {"ok": True, "insumo": xsii_vista.insumo_json(ctx, clave)}


@app.get("/entornos/xsii")
def entornos_xsii(request: Request):
    """Sin pantalla propia: con un solo proyecto va a su tablero; con varios o
    ninguno, a la pestaña Implementación de `/entornos`, que los lista."""
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    with db.get_session() as s:
        proyectos = [p.id for p in db.impl_proyectos(s)]
    if len(proyectos) == 1:
        return RedirectResponse(f"/entornos/xsii/{proyectos[0]}", status_code=303)
    return RedirectResponse("/entornos#implementacion", status_code=303)


@app.get("/entornos/xsii/{pid}", response_class=HTMLResponse)
def entornos_xsii_proyecto(request: Request, pid: str):
    _exigir_landing()
    if (sin_pase := _exigir_pase(request)):
        return sin_pase
    # El id llega como texto y se valida acá, después de la puerta de demo: un
    # 422 de FastAPI delataría que la ruta existe. Es una página, no JSON crudo.
    if not (pid.isascii() and pid.isdigit() and len(pid) <= 10 and implementacion.id_valido(int(pid))):
        raise HTTPException(404, "No existe.")
    pid = int(pid)
    with db.get_session() as s:
        p = db.impl_proyecto(s, pid)
        if p is None:
            raise HTTPException(404, "No existe.")
        nombre = p.nombre
        es_equipo = _impl_equipo_de_sesion(request, s) is not None
    return templates.TemplateResponse("xsii.html", {
        "request": request, "pid": pid, "proyecto_nombre": nombre, "es_equipo": es_equipo,
        "marca_plataforma": db.marca_plataforma()})


# ---------- Mesa de implementación: bloques 3 y 4 (docs/implementacion/API.md) ----------
# Una sola puerta por request (`_impl_actor_de`): `_actor_impl` con la sesión de
# base ya abierta (una sesión por request) y el 404 de la landing en demo. El
# `proyecto_id` de la ruta se verifica ahí contra el del actor; después toda
# consulta de db.py filtra por proyecto EN LA CONSULTA.
import io as _io
import tempfile as _tempfile
import zipfile as _zipfile

API_IMPL = "/api/implementacion/p/{pid}"
IMPL_STATUS = {"sin_permiso": 403, "inmutable": 409, "cerrada": 409, "transicion": 409,
               "mail_repetido": 409, "con_hitos": 409, "borrado": 410, "archivo_grande": 413,
               "demasiados": 429}
# Ritmo (QA-20): cada tarjeta nueva o respuesta del sindicato manda un mail a todo
# el equipo; un usuario no puede generar más de IMPL_RITMO_MAX por ventana.
IMPL_RITMO_MAX = int(os.getenv("IMPL_RITMO_MAX", "30"))
IMPL_RITMO_VENTANA_S = int(os.getenv("IMPL_RITMO_VENTANA_S", "600"))
_impl_ritmo: dict[tuple, list] = {}
_impl_ritmo_candado = threading.Lock()
IMPL_MAX_ARCHIVOS = 5                      # por pedido
IMPL_TOPE_PEDIDO = 40 * 1024 * 1024        # suma de los archivos de un pedido
IMPL_TOPE_EXPORTACION = 400 * 1024 * 1024  # bytes de archivos en el ZIP
IMPL_AVISOS_SINCRONO = False               # los tests lo prenden: el mail sale en el hilo del pedido
_MIME_SOSPECHOSOS = ("html", "xml", "svg", "javascript")


@app.exception_handler(implementacion.ErrorImpl)
async def _error_impl_json(request: Request, exc: "implementacion.ErrorImpl"):
    return JSONResponse({"detail": exc.mensaje, "codigo": exc.codigo},
                        status_code=IMPL_STATUS.get(exc.codigo, 400))


def _impl_actor_de(request: Request, pid: int, s):
    _exigir_landing()
    return _actor_impl(request, pid, s=s)[0]


def _impl_autorizar(request: Request, pid: int):
    """Para las rutas async que leen archivos: se autoriza ANTES de leerlos."""
    with db.get_session() as s:
        return _impl_actor_de(request, pid, s)


def _impl_int(valor, campo: str):
    texto = implementacion.limpiar_texto(valor)
    if not texto:
        return None
    try:
        numero = int(texto)
    except ValueError:
        raise implementacion.ErrorImpl("invalida", f"El campo {campo} no es válido.")
    if not implementacion.id_valido(numero):
        raise implementacion.ErrorImpl("invalida", f"El campo {campo} no es válido.")
    return numero


def _impl_frenar_ritmo(actor) -> None:
    """Un usuario del sindicato no manda más de IMPL_RITMO_MAX tarjetas o
    respuestas por ventana (429 con mensaje). En memoria del proceso, como los
    demás frenos del proyecto; el equipo no se frena (es quien recibe)."""
    if actor.lado != implementacion.SINDICATO:
        return
    import time
    ahora = time.time()
    with _impl_ritmo_candado:
        clave = (actor.lado, actor.id)
        hechos = [t for t in _impl_ritmo.get(clave, []) if t > ahora - IMPL_RITMO_VENTANA_S]
        if len(hechos) >= IMPL_RITMO_MAX:
            _impl_ritmo[clave] = hechos
            raise implementacion.ErrorImpl(
                "demasiados", "Mandaste muchas tarjetas y respuestas seguidas. Esperá unos minutos y seguí.")
        hechos.append(ahora)
        _impl_ritmo[clave] = hechos
        if len(_impl_ritmo) > 5000:
            _impl_ritmo.clear()


async def _impl_formulario(request: Request):
    """El formulario multipart de un envío, leído DESPUÉS de autorizar (QA-15):
    se corta por Content-Length y, si el cliente no lo declara o miente, por los
    bytes que van llegando, así un anónimo no sube cientos de MB. FastAPI
    parsea el cuerpo antes de correr la ruta si los campos se declaran como
    `File`/`Form`, por eso estas rutas lo leen a mano."""
    tope = implementacion.TOPE_FORMULARIO
    declarado = request.headers.get("content-length")
    if declarado is not None:
        try:
            if int(declarado) > tope:
                raise implementacion.ErrorImpl("archivo_grande", "El envío pesa más de 40 MB en total.")
        except ValueError:
            raise HTTPException(400, "El pedido no es válido.")
    # Con Sentry prendido (Pruebas, Demo), su integración lee el cuerpo de un
    # pedido chico ANTES de la ruta y lo deja en `request._form`. Se usa SIEMPRE
    # el mismo `request`: armar otro esperaría para siempre un cuerpo que ya se
    # leyó (así se colgó «Creando…» en Pruebas el 2026-11-15).
    if getattr(request, "_form", None) is not None:
        return request._form
    recibido = 0
    original = request.receive

    async def receive():
        nonlocal recibido
        msg = await original()
        if msg.get("type") == "http.request":
            recibido += len(msg.get("body", b""))
            if recibido > tope:
                raise implementacion.ErrorImpl("archivo_grande", "El envío pesa más de 40 MB en total.")
        return msg
    request._receive = receive
    try:
        return await request.form()
    except (HTTPException, implementacion.ErrorImpl):
        raise
    except Exception:           # cuerpo mal formado (límites, boundary, codificación): 400, nunca 500
        raise HTTPException(400, "El envío no se pudo leer.")


def _impl_campo(form, nombre: str) -> str:
    """Un campo de texto del formulario, saneado ("" si falta o vino como archivo)."""
    valor = form.get(nombre)
    return implementacion.limpiar_texto(valor) if isinstance(valor, str) else ""


def _impl_subidos(form) -> list:
    """Los archivos del formulario (`archivos` y `archivos[]`)."""
    return [u for clave in ("archivos", "archivos[]") for u in form.getlist(clave)
            if hasattr(u, "filename") and hasattr(u, "read")]


def _impl_bool(valor) -> bool:
    return str(valor or "").strip().lower() in ("1", "true", "on", "si", "sí", "yes")


async def _impl_leer_adjuntos(subidos: list) -> list:
    """[(nombre, mime, bytes)] con el tope mirado ANTES de leer de más: cada
    archivo se lee hasta TOPE+1 y se corta ahí."""
    # Un campo de archivo vacío (nada elegido: sin nombre y sin bytes) se ignora;
    # uno con contenido y sin nombre entra como «archivo», no se pierde (QA-17).
    subidos = [u for u in subidos if u is not None and ((u.filename or "").strip() or (u.size or 0) > 0)]
    if len(subidos) > IMPL_MAX_ARCHIVOS:
        raise implementacion.ErrorImpl("archivos", f"Hasta {IMPL_MAX_ARCHIVOS} archivos por vez.")
    salida, total = [], 0
    for u in subidos:
        datos = await u.read(implementacion.TOPE_ARCHIVO + 1)
        nombre = implementacion.nombre_seguro(u.filename)
        motivo = implementacion.validar_archivo(nombre, len(datos))
        if motivo:
            raise implementacion.ErrorImpl("archivo_grande" if len(datos) > implementacion.TOPE_ARCHIVO
                                           else "archivo", motivo)
        total += len(datos)
        if total > IMPL_TOPE_PEDIDO:
            raise implementacion.ErrorImpl("archivo_grande", "Los archivos de un envío pesan más de 40 MB en total.")
        salida.append((nombre, implementacion.mime_seguro(u.content_type), datos))
    return salida


# ----- Formas del contrato -----
def _impl_tarjeta_dict(t, actor, etapas: dict, n_mensajes: int = 0, n_archivos: int = 0,
                       edicion: tuple = None) -> dict:
    """`edicion` = (cuándo, quién) de la última corrección, si la hubo (I19)."""
    tipo = implementacion.TIPOS.get(t.tipo, {})
    return {
        "editada": bool(edicion), "editada_en": edicion[0] if edicion else "",
        "editada_por": edicion[1] if edicion else "",
        "id": t.id, "numero": t.numero, "codigo": t.codigo, "tipo": t.tipo, "tipo_nombre": tipo.get("nombre", t.tipo),
        "color": tipo.get("color", ""), "icono": tipo.get("icono", ""), "titulo": t.titulo,
        "estado": t.estado, "estado_nombre": implementacion.NOMBRES_ESTADO.get(t.estado, t.estado),
        "espera": t.lado_que_espera, "espera_texto": implementacion.texto_espera(t.lado_que_espera),
        "me_toca": bool(t.lado_que_espera) and t.lado_que_espera == actor.lado,
        "etapa_id": t.etapa_id, "etapa_nombre": etapas.get(t.etapa_id, ""), "hito_id": t.hito_id,
        "responsable": t.responsable, "fecha_limite": t.fecha_limite,
        "vencida": implementacion.vencida(t.fecha_limite, t.estado),
        "autor_nombre": t.autor_nombre, "autor_lado": t.autor_lado,
        "creada_en": t.creada, "actualizada_en": t.actualizada,
        "n_mensajes": n_mensajes, "n_archivos": n_archivos,
    }


def _impl_archivo_dict(a, actor) -> dict:
    borrado = bool(a.borrado_en)
    return {
        "id": a.id, "codigo": a.codigo, "nombre": a.nombre, "mime": a.mime, "tamano": a.tamano,
        "datos_personales": a.datos_personales, "subido_por": a.subido_por_nombre,
        "subido_lado": a.subido_por_lado, "subido_en": a.subido_en, "mensaje_id": a.mensaje_id,
        "borrado": borrado, "borrado_por": a.borrado_por_nombre, "borrado_en": a.borrado_en,
        "puede_bajar": implementacion.puede_bajar_archivo(actor.lado, actor.id, a.datos_personales,
                                                          a.subido_por_lado, a.subido_por_id, borrado=borrado),
        "puede_borrar": (not borrado) and implementacion.puede_borrar_archivo(
            actor.lado, actor.id, a.subido_por_lado, a.subido_por_id),
    }


def _impl_detalle(s, pid: int, tid: int, actor) -> dict:
    """La tarjeta con su hilo, archivos, traza y lo que ESTE actor puede hacer.
    Lo «solo equipo» se filtra en la consulta de `db.impl_hilo`."""
    h = db.impl_hilo(s, pid, tid, actor.lado)
    if not h:
        raise HTTPException(404, "No existe.")
    t = h["tarjeta"]
    etapas = {e.id: e.nombre for e in db.impl_etapas(s, pid)}
    vigentes = sum(1 for a in h["archivos"] if not a.borrado_en)
    refs = db.impl_refs(s, pid, [t.titulo] + [m.texto for m in h["mensajes"]], actor.lado)
    tarjeta = _impl_tarjeta_dict(t, actor, etapas, len(h["mensajes"]), vigentes,
                                 db.impl_ediciones(s, pid, [t.id]).get(t.id))
    tarjeta["refs"] = refs[0]
    if t.tipo == implementacion.ENTREGA:
        recibida = t.estado == implementacion.CERRADA and bool(t.resuelta_en)
        tarjeta["recibida_por"] = t.resuelta_por_nombre if recibida else ""
        tarjeta["recibida_en"] = t.resuelta_en if recibida else ""
    salida = {
        "tarjeta": tarjeta,
        "mensajes": [{"id": m.id, "codigo": implementacion.codigo_mensaje(t.codigo, m.orden, bool(m.solo_equipo))
                      if m.orden else "", "orden": m.orden,
                      "autor_nombre": m.autor_nombre, "autor_lado": m.autor_lado,
                      "texto": m.texto, "solo_equipo": m.solo_equipo, "creado_en": m.creado,
                      "mio": m.autor_lado == actor.lado and m.autor_id == actor.id, "refs": refs[i + 1]}
                     for i, m in enumerate(h["mensajes"])],
        "archivos": [_impl_archivo_dict(a, actor) for a in h["archivos"]],
        "eventos": [{"quien": e.actor_nombre, "lado": e.actor_lado, "cuando": e.cuando, "que": e.accion,
                     "texto": implementacion.texto_evento(e.accion, e.detalle),
                     **({"cambios": e.detalle.get("cambios") or []} if e.accion == "editar" else {})}
                    for e in h["eventos"]],
        "acciones": implementacion.acciones_de(t.tipo, t.estado, t.lado_que_espera, actor.lado, t.autor_lado),
        "relacionadas": db.impl_relacionadas(s, pid, "tarjeta", t.id, actor.lado),
    }
    if t.tipo == implementacion.AVISO:
        salida["lecturas"] = [{"nombre": l.nombre, "lado": l.lado, "cuando": l.cuando}
                              for l in db.impl_lecturas_aviso(s, pid, t.id)]
    return salida


# ----- Avisos por mail (I6) -----
def _impl_destinatarios(s, pid: int, lado: str) -> list:
    """Mails de las personas activas de ese lado. Equipo: el mail de su
    UsuarioPlataforma, si lo tiene. Sindicato: los usuarios del proyecto."""
    if lado == implementacion.SINDICATO:
        mails = [u.mail for u in db.impl_usuarios(s, pid) if u.activo]
    else:
        mails = [u.email for u in s.exec(select(db.UsuarioPlataforma).where(
            db.UsuarioPlataforma.activo == True)).all() if u.email]                   # noqa: E712
    return sorted({m.strip().lower() for m in mails if correo.destino_valido(m)})


def _impl_preparar_aviso(s, request: Request, pid: int, tarjeta, lado_destino: str, motivo: str):
    """(mails, asunto, cuerpo) o None. Se arma adentro de la sesión del pedido;
    se envía después, fuera de ella."""
    if not lado_destino or not correo.habilitado():
        return None
    mails = _impl_destinatarios(s, pid, lado_destino)
    if not mails:
        return None
    proyecto = db.impl_proyecto(s, pid)
    # El origen sale de la URL pública del entorno, NUNCA del header Host del
    # pedido (QA-08: un usuario del sindicato podía mandarle al equipo un mail
    # con un enlace a otro dominio). Sin URL pública (local), sin enlace absoluto.
    base = entorno.url_publica()
    enlace = base + implementacion.enlace_codigo(pid, tarjeta.codigo) if base else ""
    asunto, cuerpo = correo.texto_aviso_mesa(proyecto.nombre if proyecto else "", tarjeta.numero,
                                             tarjeta.titulo, enlace, motivo, codigo=tarjeta.codigo)
    return mails, asunto, cuerpo


def _impl_enviar_aviso(aviso) -> None:
    """Sale en un hilo aparte: ni demora ni tumba el pedido. Con el canal
    apagado no hace nada."""
    if not aviso:
        return
    mails, asunto, cuerpo = aviso

    def _enviar_todos():
        for m in mails:
            try:
                correo.enviar(m, asunto, cuerpo)
            except Exception:
                logging.getLogger(__name__).warning("impl: aviso por mail fallido")
    if IMPL_AVISOS_SINCRONO:
        _enviar_todos()
    else:
        threading.Thread(target=_enviar_todos, daemon=True).start()


# ----- Página -----
@app.get("/implementacion", response_class=HTMLResponse)
def impl_inicio(request: Request, p: IdImplOpt = None):
    """La mesa. El equipo elige el proyecto con `?p=` (sin él, el primero
    activo); el sindicato entra siempre al suyo."""
    _exigir_landing()
    with db.get_session() as s:
        actor, pid = _actor_impl(request, p, s=s)
        es_equipo = actor.lado == implementacion.EQUIPO
        proyectos = [{"id": x.id, "nombre": x.nombre} for x in db.impl_proyectos(s) if x.activo] if es_equipo else []
        if pid is None and proyectos:
            pid = proyectos[0]["id"]
        proy = db.impl_proyecto(s, pid) if pid else None
        proyecto = {"id": proy.id, "nombre": proy.nombre} if proy else None
    contexto = {
        "request": request, "marca_plataforma": db.marca_plataforma(),
        "yo": {"lado": actor.lado, "nombre": actor.nombre}, "es_equipo": es_equipo,
        "proyecto": proyecto, "proyectos": proyectos,
        "api": API_IMPL.format(pid=pid) if pid else "",
        "tipos": [{"id": k, **implementacion.TIPOS[k]} for k in implementacion.ORDEN_TIPOS],
        "estados": [{"id": e, "nombre": implementacion.NOMBRES_ESTADO[e]} for e in implementacion.ESTADOS],
    }
    try:
        templates.get_template("impl_mesa.html")
    except Exception:
        # Mientras la pantalla de la mesa no está en el árbol, la provisoria.
        return templates.TemplateResponse("impl_inicio.html", {
            "request": request, "marca_plataforma": contexto["marca_plataforma"], "nombre": actor.nombre,
            "lado": actor.lado, "proyecto": proyecto["nombre"] if proyecto else "",
            "proyectos": proyectos, "es_equipo": es_equipo})
    return templates.TemplateResponse("impl_mesa.html", contexto)


# ----- Resumen y tarjetas -----
@app.get(API_IMPL + "/resumen")
def api_impl_resumen(request: Request, pid: IdImpl):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        return db.impl_resumen(s, pid, actor.lado)


@app.get(API_IMPL + "/tarjetas")
def api_impl_tarjetas(request: Request, pid: IdImpl, vista: str = "pendientes", estado: str = "", tipo: str = "",
                      etapa_id: IdImplOpt = None, q: str = ""):
    if vista not in ("pendientes", "todas"):
        raise HTTPException(400, "La vista es pendientes o todas.")
    if estado and estado not in implementacion.ESTADOS:
        raise HTTPException(400, "El estado no es válido.")
    if tipo and tipo not in implementacion.TIPOS:
        raise HTTPException(400, "El tipo no es válido.")
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        tarjetas = db.impl_buscar_tarjetas(s, pid, actor.lado, vista, estado or None, tipo or None, etapa_id, q)
        nm, na = db.impl_conteos(s, pid, actor.lado, [t.id for t in tarjetas])
        etapas = {e.id: e.nombre for e in db.impl_etapas(s, pid)}
        ediciones = db.impl_ediciones(s, pid, [t.id for t in tarjetas])
        return {"tarjetas": [_impl_tarjeta_dict(t, actor, etapas, int(nm.get(t.id, 0)), int(na.get(t.id, 0)),
                                                ediciones.get(t.id)) for t in tarjetas]}


@app.post(API_IMPL + "/tarjetas")
async def api_impl_tarjeta_crear(request: Request, pid: IdImpl):
    await run_in_threadpool(_impl_autorizar, request, pid)        # ANTES de leer el cuerpo (QA-15)
    form = await _impl_formulario(request)
    try:
        adjuntos = await _impl_leer_adjuntos(_impl_subidos(form))
        tipo, titulo, texto = (_impl_campo(form, k) for k in ("tipo", "titulo", "texto"))
        fecha_limite, responde_a = _impl_campo(form, "fecha_limite"), _impl_campo(form, "responde_a")
        et, hi = _impl_int(_impl_campo(form, "etapa_id"), "etapa"), _impl_int(_impl_campo(form, "hito_id"), "hito")
        con_datos_personales = _impl_bool(_impl_campo(form, "datos_personales"))
    finally:
        await form.close()

    def _trabajo():
        with db.get_session() as s:
            actor = _impl_actor_de(request, pid, s)
            _impl_frenar_ritmo(actor)
            original = None
            if responde_a:
                original = db.impl_tarjeta_por_codigo_o_id(s, pid, responde_a)
                if not original:
                    raise implementacion.ErrorImpl(
                        "responde_a", "La tarjeta que querés responder no existe en este proyecto.")
            # La tarjeta, su primer mensaje y sus archivos, en UNA transacción.
            t = db.impl_crear_tarjeta(s, pid, actor, tipo, titulo, texto, etapa_id=et, hito_id=hi,
                                      fecha_limite=fecha_limite, responde_a=original.id if original else None,
                                      adjuntos=adjuntos, datos_personales=con_datos_personales)
            if t is None:
                raise HTTPException(404, "No existe.")
            destino = (implementacion.otro_lado(actor.lado) if t.tipo == implementacion.AVISO
                       else t.lado_que_espera)
            aviso = _impl_preparar_aviso(s, request, pid, t, destino, "nueva")
            salida = {"tarjeta": _impl_detalle(s, pid, t.id, actor)["tarjeta"]}
            return salida, aviso
    salida, aviso = await run_in_threadpool(_trabajo)
    _impl_enviar_aviso(aviso)
    return salida


@app.get(API_IMPL + "/tarjetas/{tid}")
def api_impl_tarjeta(request: Request, pid: IdImpl, tid: IdImpl):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        return _impl_detalle(s, pid, tid, actor)


@app.post(API_IMPL + "/tarjetas/{tid}/responder")
async def api_impl_responder(request: Request, pid: IdImpl, tid: IdImpl):
    await run_in_threadpool(_impl_autorizar, request, pid)        # ANTES de leer el cuerpo (QA-15)
    form = await _impl_formulario(request)
    try:
        adjuntos = await _impl_leer_adjuntos(_impl_subidos(form))
        texto, estado_nuevo = _impl_campo(form, "texto"), _impl_campo(form, "estado_nuevo")
        nota = _impl_bool(_impl_campo(form, "solo_equipo"))
        con_datos_personales = _impl_bool(_impl_campo(form, "datos_personales"))
    finally:
        await form.close()

    def _trabajo():
        with db.get_session() as s:
            actor = _impl_actor_de(request, pid, s)
            _impl_frenar_ritmo(actor)
            # Mensaje + estado + archivos: UNA transacción (si un adjunto falla no cambia nada).
            m = db.impl_responder(s, pid, tid, actor, texto=texto, estado_nuevo=estado_nuevo or None,
                                  solo_equipo=nota, adjuntos=adjuntos, datos_personales=con_datos_personales)
            if m is None:
                raise HTTPException(404, "No existe.")
            t = db.impl_tarjeta(s, pid, tid)
            aviso = None
            if not nota and t.lado_que_espera and t.lado_que_espera != actor.lado:
                aviso = _impl_preparar_aviso(s, request, pid, t, t.lado_que_espera, "respuesta")
            return _impl_detalle(s, pid, tid, actor), aviso
    salida, aviso = await run_in_threadpool(_trabajo)
    _impl_enviar_aviso(aviso)
    return salida


@app.post(API_IMPL + "/tarjetas/{tid}/aprobacion")
def api_impl_aprobacion(request: Request, pid: IdImpl, tid: IdImpl, datos: dict = Body(...)):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if not isinstance(datos.get("aprobar"), bool):
            raise HTTPException(400, "Falta decir si se aprueba o se rechaza.")
        t = db.impl_resolver_aprobacion(s, pid, tid, actor, datos["aprobar"], str(datos.get("texto") or ""))
        if t is None:
            raise HTTPException(404, "No existe.")
        return _impl_detalle(s, pid, tid, actor)


@app.post(API_IMPL + "/tarjetas/{tid}/entrega")
def api_impl_entrega(request: Request, pid: IdImpl, tid: IdImpl, datos: dict = Body(...)):
    """I16: quien recibe una entrega de archivo la da por recibida
    (`recibido: true`, texto opcional) o avisa un problema (`recibido: false`,
    texto obligatorio). Mail a quien la mandó solo en «problema»."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if not isinstance(datos.get("recibido"), bool):
            raise HTTPException(400, "Falta decir si se recibió o hay un problema.")
        if datos.get("texto") is not None and not isinstance(datos.get("texto"), str):
            raise HTTPException(400, "El texto no es válido.")
        _impl_frenar_ritmo(actor)
        t = db.impl_entrega(s, pid, tid, actor, datos["recibido"], datos.get("texto") or "")
        if t is None:
            raise HTTPException(404, "No existe.")
        aviso = None
        if not datos["recibido"] and t.lado_que_espera and t.lado_que_espera != actor.lado:
            aviso = _impl_preparar_aviso(s, request, pid, t, t.lado_que_espera, "problema")
        salida = _impl_detalle(s, pid, tid, actor)
    _impl_enviar_aviso(aviso)
    return salida


@app.post(API_IMPL + "/tarjetas/{tid}/leido")
def api_impl_leido(request: Request, pid: IdImpl, tid: IdImpl):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if db.impl_marcar_leido_aviso(s, pid, tid, actor) is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True}


@app.post(API_IMPL + "/tarjetas/{tid}/reasignar")
def api_impl_reasignar(request: Request, pid: IdImpl, tid: IdImpl, datos: dict = Body(...)):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        t = db.impl_reasignar(s, pid, tid, actor, str(datos.get("responsable") or ""),
                              str(datos.get("responsable_lado") or ""))
        if t is None:
            raise HTTPException(404, "No existe.")
        return _impl_detalle(s, pid, tid, actor)


@app.post(API_IMPL + "/tarjetas/{tid}/editar")
def api_impl_editar(request: Request, pid: IdImpl, tid: IdImpl, datos: dict = Body(...)):
    """I19: el equipo corrige título, texto, fase, hito o fecha límite. Un campo
    ausente no se toca; `fecha_limite: ""`, `etapa_id: null` e `hito_id: null` lo
    quitan. Deja el registro de lo anterior (quién, cuándo, antes y después)."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if actor.lado != implementacion.EQUIPO:
            raise implementacion.ErrorImpl("sin_permiso", "Las tarjetas las corrige el equipo.")
        campos = {k: datos[k] for k in implementacion.CAMPOS_EDITABLES if k in datos}
        for k in ("titulo", "texto", "fecha_limite"):
            if k in campos and campos[k] is not None and not isinstance(campos[k], str):
                raise implementacion.ErrorImpl("invalida", f"El campo {k} no es válido.")
        for k in ("titulo", "texto"):
            if k in campos and campos[k] is None:
                raise implementacion.ErrorImpl("invalida", f"El campo {k} no es válido.")
        if campos.get("fecha_limite") is None and "fecha_limite" in campos:
            campos["fecha_limite"] = ""
        t = db.impl_editar_tarjeta(s, pid, tid, actor, **campos)
        if t is None:
            raise HTTPException(404, "No existe.")
        return _impl_detalle(s, pid, tid, actor)


# ----- Archivos y carpetas -----
def _impl_rechazar_otro_sitio(request: Request) -> None:
    """Un GET con efecto (bajar un archivo, exportar) no se acepta si el navegador
    dice que lo disparó otro sitio (`Sec-Fetch-Site: cross-site`)."""
    if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
        raise HTTPException(403, "Este pedido viene de otro sitio.")


def _impl_cabecera_descarga(nombre: str) -> str:
    ascii_ = "".join(c if (c.isascii() and c.isprintable() and c not in '"\\;') else "_" for c in nombre) or "archivo"
    return f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nombre)}"


@app.get(API_IMPL + "/archivos/{aid}/ficha")
def api_impl_archivo_ficha(request: Request, pid: IdImpl, aid: IdImpl):
    """Los metadatos del archivo y lo que lo relaciona; sin bytes y sin
    registrar una descarga."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        f = db.impl_ficha_archivo(s, pid, aid, actor.lado)
        if f is None:
            raise HTTPException(404, "No existe.")
        t = f["tarjeta"]
        return {"archivo": _impl_archivo_dict(f["archivo"], actor),
                "tarjeta": {"id": t.id, "numero": t.numero, "codigo": t.codigo, "titulo": t.titulo,
                            "estado": t.estado} if t else None,
                "relacionadas": f["relacionadas"]}


@app.get(API_IMPL + "/buscar")
def api_impl_buscar(request: Request, pid: IdImpl, codigo: str = ""):
    """El buscador único: un código lleva a la cosa. 404 si no existe en este
    proyecto o este lector no la puede ver (no se revela que existe)."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        r = db.impl_buscar_codigo(s, pid, implementacion.limpiar_texto(codigo), actor.lado)
        if r is None:
            raise HTTPException(404, "No existe.")
        return r


@app.get(API_IMPL + "/archivos/{aid}")
def api_impl_archivo(request: Request, pid: IdImpl, aid: IdImpl):
    """Siempre como descarga (attachment), nunca HTML ni SVG en línea. Es un GET
    que registra la descarga (QA-21): se queda GET porque es la navegación del
    propio usuario (cookie SameSite=Lax), pero un pedido que el navegador marca
    como de OTRO sitio se rechaza."""
    _impl_rechazar_otro_sitio(request)
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        res = db.impl_bajar_archivo(s, pid, aid, actor)
        if res is None:
            raise HTTPException(404, "No existe.")
        arch, datos = res
        mime = (arch.mime or "").lower()
        if not mime or any(x in mime for x in _MIME_SOSPECHOSOS):
            mime = "application/octet-stream"
        return BinResponse(content=datos, media_type=mime, headers={
            "Content-Disposition": _impl_cabecera_descarga(implementacion.nombre_seguro(arch.nombre)),
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'"})


@app.post(API_IMPL + "/archivos/{aid}/borrar")
def api_impl_archivo_borrar(request: Request, pid: IdImpl, aid: IdImpl):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if db.impl_borrar_archivo(s, pid, aid, actor) is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True}


@app.get(API_IMPL + "/carpetas")
def api_impl_carpetas(request: Request, pid: IdImpl, sentido: str = "entrada"):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        filas = db.impl_carpetas(s, pid, actor, sentido)
    etapas, vistos = [], {}
    for f in filas:
        clave = f["etapa_id"]
        if clave not in vistos:
            vistos[clave] = {"etapa": f["etapa"] or "Sin etapa", "etapa_id": clave, "archivos": []}
            etapas.append(vistos[clave])
        vistos[clave]["archivos"].append({
            "id": f["id"], "codigo": f["codigo"], "nombre": f["nombre"], "mime": f["mime"], "tamano": f["tamano"],
            "datos_personales": f["datos_personales"], "subido_por": f["subido_por"],
            "subido_lado": f["subido_lado"], "subido_en": f["subido_en"], "mensaje_id": f["mensaje_id"],
            "borrado": f["borrado"], "borrado_por": f["borrado_por"], "borrado_en": f["borrado_en"],
            "puede_bajar": f["puede_bajar"], "puede_borrar": f["puede_borrar"],
            "tarjeta_id": f["tarjeta_id"], "tarjeta_numero": f["tarjeta_numero"],
            "tarjeta_codigo": f["tarjeta_codigo"], "tarjeta_tipo": f["tarjeta_tipo"],
            "recibida_por": f["recibida_por"], "recibida_en": f["recibida_en"],
            "tarjeta_titulo": f["tarjeta_titulo"]})
    return {"etapas": etapas}


# ----- Aprobaciones -----
@app.get(API_IMPL + "/aprobaciones")
def api_impl_aprobaciones(request: Request, pid: IdImpl):
    with db.get_session() as s:
        _impl_actor_de(request, pid, s)
        filas = db.impl_aprobaciones_registro(s, pid)
    return {"aprobaciones": [{
        "numero": f["numero"], "codigo": f["codigo"], "titulo": f["titulo"], "estado": f["estado"],
        "pedida_por": f["autor"],
        "pedida_en": f["creada"], "resuelta_por": f["resuelta_por"], "resuelta_en": f["resuelta_en"],
        "texto": f["texto"], "etapa": f["etapa"]} for f in filas]}


@app.get(API_IMPL + "/aprobaciones.csv")
def api_impl_aprobaciones_csv(request: Request, pid: IdImpl):
    with db.get_session() as s:
        _impl_actor_de(request, pid, s)
        filas = db.impl_aprobaciones(s, pid)
    return BinResponse(content=implementacion.aprobaciones_csv(filas).encode("utf-8"),
                       media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="aprobaciones.csv"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# ----- Plan operativo -----
@app.get(API_IMPL + "/plan")
def api_impl_plan(request: Request, pid: IdImpl):
    with db.get_session() as s:
        _impl_actor_de(request, pid, s)
        return _impl_cuerpo_plan(s, pid)


def _impl_cuerpo_plan(s, pid: int) -> dict:
    """El plan con sus fechas y la proyección semana por semana (None sin fechas)."""
    etapas = db.impl_plan(s, pid)
    proy = db.impl_proyecto(s, pid)
    cal = implementacion.calendario(
        [{"id": e["id"], "fecha_desde": e["fecha_desde"], "fecha_hasta": e["fecha_hasta"]} for e in etapas],
        fechas.hoy_texto())
    if cal is not None:
        cal["acordadas"] = bool(proy.fechas_acordadas)
    return {"etapas": etapas, "calendario": cal, "fechas_acordadas": bool(proy.fechas_acordadas)}


def _impl_exigir_equipo_api(actor) -> None:
    if actor.lado != implementacion.EQUIPO:
        raise implementacion.ErrorImpl("sin_permiso", "El plan lo edita el equipo.")


@app.post(API_IMPL + "/plan/hitos")
def api_impl_hito_nuevo(request: Request, pid: IdImpl, datos: dict = Body(...)):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        _impl_exigir_equipo_api(actor)
        h = db.impl_agregar_hito(s, pid, _impl_int(datos.get("etapa_id"), "etapa") or 0,
                                 str(datos.get("texto") or ""), actor)
        if h is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True, "etapas": db.impl_plan(s, pid)}


@app.post(API_IMPL + "/plan/hitos/{hid}")
def api_impl_hito(request: Request, pid: IdImpl, hid: IdImpl, datos: dict = Body(...)):
    """Tildar lo pueden los dos lados; texto, orden y borrar, solo el equipo.
    Se valida TODO antes de escribir y se escribe en una sola transacción
    (QA-26): un texto inválido no deja el tildado a medias."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        if any(k in datos for k in ("texto", "orden", "borrar")):
            _impl_exigir_equipo_api(actor)
        if db._impl_hito(s, pid, hid, bloquear=False) is None:
            raise HTTPException(404, "No existe.")
        orden = _impl_int(datos.get("orden"), "orden") if "orden" in datos else None
        texto = None
        if "texto" in datos and datos.get("borrar") is not True:
            texto = implementacion.limpiar_texto(datos["texto"])
            if not texto:
                raise implementacion.ErrorImpl("texto", "El hito necesita un texto.")
            implementacion.exigir_largo(texto, implementacion.TOPE_HITO, "El hito")
        borrar = datos.get("borrar") is True
        editar = not borrar and ("texto" in datos or "orden" in datos)
        if "hecho" in datos:
            db.impl_tildar_hito(s, pid, hid, actor, _impl_bool(datos["hecho"]), commit=False)
        if editar:
            db.impl_editar_hito(s, pid, hid, actor, texto=texto, orden=orden, commit=False)
        if borrar:
            if not db.impl_borrar_hito(s, pid, hid, actor):      # commitea todo lo anterior
                raise HTTPException(404, "No existe.")
        else:
            s.commit()
        return {"ok": True, "etapas": db.impl_plan(s, pid)}


@app.post(API_IMPL + "/plan/etapas/{eid}")
def api_impl_etapa(request: Request, pid: IdImpl, eid: IdImpl, datos: dict = Body(...)):
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        _impl_exigir_equipo_api(actor)
        if db.impl_renombrar_etapa(s, pid, eid, actor, str(datos.get("nombre") or "")) is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True, "etapas": db.impl_plan(s, pid)}


@app.post(API_IMPL + "/plan/fechas")
def api_impl_plan_fechas(request: Request, pid: IdImpl, datos: dict = Body(...)):
    """Fechas tentativas (o acordadas) de las fases. Solo equipo; todo o nada."""
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        _impl_exigir_equipo_api(actor)
        acordadas = datos.get("acordadas")   # bool o None; otra cosa la rechaza db
        if not db.impl_fechar_plan(s, pid, actor, datos.get("etapas"), acordadas):
            raise HTTPException(404, "No existe.")
        return {"ok": True, **_impl_cuerpo_plan(s, pid)}


# ----- Exportación (I3): solo el equipo -----
def _impl_fila(obj, excluir=("datos",)) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in excluir}


def _impl_armar_zip(s, pid: int, datos: dict, con_archivos: bool = True):
    """El ZIP en un archivo temporal (se desborda a disco pasados 16 MB). Sin
    `con_archivos` lleva todo menos los bytes de los archivos (la lista sigue)."""
    import csv as _csv
    import json as _json
    bajados = [a for a in datos["archivos"] if not a.borrado_en] if con_archivos else []
    peso = sum(a.tamano for a in bajados)
    if peso > IMPL_TOPE_EXPORTACION:
        raise implementacion.ErrorImpl(
            "archivo_grande",
            f"Los archivos vigentes del proyecto pesan {peso // (1024 * 1024)} MB y un ZIP admite hasta "
            f"{IMPL_TOPE_EXPORTACION // (1024 * 1024)} MB. Bajá la exportación sin archivos "
            f"(agregá ?sin_archivos=1) y los archivos de a uno desde la mesa.")
    numero_de = {t.id: t.numero for t in datos["tarjetas"]}
    sal = _tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
    with _zipfile.ZipFile(sal, "w", _zipfile.ZIP_DEFLATED) as z:
        def json_(nombre, contenido):
            z.writestr(nombre, _json.dumps(contenido, ensure_ascii=False, indent=2, default=str))
        json_("proyecto.json", _impl_fila(datos["proyecto"]))
        json_("etapas.json", [_impl_fila(x) for x in datos["etapas"]])
        json_("hitos.json", [_impl_fila(x) for x in datos["hitos"]])
        mensajes = {}
        for m in datos["mensajes"]:
            mensajes.setdefault(m.tarjeta_id, []).append(_impl_fila(m))
        archivos_de = {}
        for a in datos["archivos"]:
            archivos_de.setdefault(a.tarjeta_id, []).append(_impl_fila(a))
        json_("tarjetas.json", [{**_impl_fila(t), "mensajes": mensajes.get(t.id, []),
                                 "archivos": archivos_de.get(t.id, [])} for t in datos["tarjetas"]])
        json_("eventos.json", [_impl_fila(x) for x in datos["eventos"]])
        json_("descargas.json", [_impl_fila(x) for x in datos["descargas"]])
        json_("lecturas_aviso.json", [_impl_fila(x) for x in datos["lecturas"]])
        json_("relaciones.json", [_impl_fila(x) for x in datos["relaciones"]])
        json_("contadores.json", [_impl_fila(x) for x in datos["contadores"]])
        json_("usuarios.json", [_impl_fila(x, excluir=("clave_hash",)) for x in datos["usuarios"]])
        json_("aprobaciones.json", datos["aprobaciones"])
        z.writestr("aprobaciones.csv", implementacion.aprobaciones_csv(datos["aprobaciones"]))
        tabla = _io.StringIO()
        w = _csv.writer(tabla, delimiter=";", lineterminator="\r\n")
        w.writerow(["Número", "Tipo", "Título", "Estado", "Espera", "Autor", "Responsable", "Fecha límite", "Creada",
                    "Código"])
        for t in datos["tarjetas"]:
            w.writerow([t.numero, t.tipo, implementacion._celda(t.titulo),
                        implementacion.NOMBRES_ESTADO.get(t.estado, t.estado), t.lado_que_espera,
                        implementacion._celda(t.autor_nombre), implementacion._celda(t.responsable),
                        t.fecha_limite, t.creada, t.codigo])
        z.writestr("tarjetas.csv", "﻿" + tabla.getvalue())
        # Los códigos de todo: tarjetas, archivos, hitos y las relaciones entre ellos, legibles.
        codigo_de = {("tarjeta", t.id): t.codigo for t in datos["tarjetas"]}
        codigo_de.update({("archivo", a.id): a.codigo for a in datos["archivos"]})
        codigo_de.update({("hito", h.id): h.codigo for h in datos["hitos"]})
        tarj = {t.id: t.codigo for t in datos["tarjetas"]}
        for m in datos["mensajes"]:
            if m.orden and m.tarjeta_id in tarj:
                codigo_de[("mensaje", m.id)] = implementacion.codigo_mensaje(tarj[m.tarjeta_id], m.orden,
                                                                             bool(m.solo_equipo))
        rel = _io.StringIO()
        w = _csv.writer(rel, delimiter=";", lineterminator="\r\n")
        w.writerow(["Origen", "Clase", "Destino", "Solo equipo", "Creada", "Por"])
        for r in datos["relaciones"]:
            w.writerow([codigo_de.get((r.origen_tipo, r.origen_id), f"{r.origen_tipo}:{r.origen_id}"), r.clase,
                        codigo_de.get((r.destino_tipo, r.destino_id), f"{r.destino_tipo}:{r.destino_id}"),
                        "sí" if r.solo_equipo else "no", r.creada_en, implementacion._celda(r.creada_por_nombre)])
        z.writestr("relaciones.csv", "﻿" + rel.getvalue())
        arch = _io.StringIO()
        w = _csv.writer(arch, delimiter=";", lineterminator="\r\n")
        w.writerow(["Código", "Tarjeta", "Nombre", "Tamaño", "Subido por", "Subido", "Borrado"])
        for a in datos["archivos"]:
            w.writerow([a.codigo, tarj.get(a.tarjeta_id, ""), implementacion._celda(a.nombre), a.tamano,
                        implementacion._celda(a.subido_por_nombre), a.subido_en, a.borrado_en])
        z.writestr("archivos.csv", "﻿" + arch.getvalue())
        for a in bajados:
            z.writestr(f"archivos/{numero_de.get(a.tarjeta_id, 0):04d}/{a.id}-{implementacion.nombre_seguro(a.nombre)}",
                       db.impl_bytes_archivo(s, pid, a.id))
    sal.seek(0)
    return sal


@app.get(API_IMPL + "/exportar.zip")
def api_impl_exportar(request: Request, pid: IdImpl, sin_archivos: bool = False):
    """GET que deja un evento (QA-21): ver `api_impl_archivo`."""
    _impl_rechazar_otro_sitio(request)
    with db.get_session() as s:
        actor = _impl_actor_de(request, pid, s)
        _impl_exigir_equipo_api(actor)
        datos = db.impl_exportacion(s, pid, actor)
        if datos is None:
            raise HTTPException(404, "No existe.")
        sal = _impl_armar_zip(s, pid, datos, con_archivos=not sin_archivos)

    def _trozos():
        try:
            while True:
                bloque = sal.read(256 * 1024)
                if not bloque:
                    break
                yield bloque
        finally:
            sal.close()
    return StreamingResponse(_trozos(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="implementacion-{pid}-{fechas.hoy_texto()}.zip"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# ----- Equipo: semilla del plan operativo (I7) -----
@app.post(API_IMPL_EQUIPO + "/proyectos/{proyecto_id}/hitos-semilla")
def api_impl_hitos_semilla(request: Request, proyecto_id: IdImpl):
    """Carga los hitos de La Bancaria (data/implementacion/hitos_bancaria.json)
    en un proyecto que todavía no tiene hitos."""
    actor = _impl_equipo_api(request)
    with db.get_session() as s:
        n = db.impl_cargar_hitos_semilla(s, proyecto_id, actor, implementacion.cargar_hitos_semilla())
        if n is None:
            raise HTTPException(404, "No existe.")
        return {"ok": True, "cargados": n}


# =====================================================================
# Fiesta de Fin de Año: entradas con pago por MercadoPago (PLAN_FIESTA.md)
# =====================================================================
# Subproducto aparte de Colm3na, en Herramientas de /entornos: existe donde
# existe la landing (local y Pruebas, 404 en Demo). Dos apps -- la del afiliado
# (/fiesta) y la del sindicato (/fiesta/sindicato) -- con login propio cada una
# y sus cookies (sesion_fiesta / sesion_fiesta_op). Las del afiliado y el
# webhook son públicas (sin PIN): ni el afiliado ni MercadoPago tienen el pase.
# Reglas puras en fiesta.py, MercadoPago en mercadopago.py, datos en db.py.
# El sindicato nunca maneja dinero: la plata va de MercadoPago a su cuenta.
_intentos_fiesta: dict[str, list] = {}       # freno por IP del login del afiliado
_intentos_fiesta_op: dict[str, list] = {}    # ... y del personal del sindicato
API_FIESTA = "/api/fiesta"
API_FIESTA_SIND = "/api/fiesta/sindicato"
CLAVE_MINIMA_FIESTA = 8
CLAVE_INICIAL_MINIMA_FIESTA = 6
FIESTA_TOPE_CSV_BYTES = 2 * 1024 * 1024
from sqlalchemy import func as _sa_func
_HASH_RELLENO_FIESTA = auth.hashear_clave(secrets.token_hex(8))
_RE_USUARIO_FIESTA = re.compile(r"^[a-z0-9._-]{3,30}$")


def _base_url(request: Request) -> str:
    """El origen público de la app: el configurado en URL_PUBLICA si existe; si
    no, el del pedido (https en Pruebas, detrás del proxy)."""
    return os.getenv("URL_PUBLICA", "").strip().rstrip("/") or str(request.base_url).rstrip("/")


def _fiesta_cookie(request: Request, rol: str) -> None:
    """401 apenas se ve que no hay una sesión vigente de ese rol, ANTES de mirar
    si hay evento o qué se mandó: sin sesión no se responde nada más."""
    if not sesion_actual(request, rol):
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")


def _fiesta_evento_o_404(s):
    ev = db.fiesta_evento_activo(s)
    if not ev:
        raise HTTPException(404, "Todavía no hay una fiesta activa.")
    return ev


def _fiesta_afiliado(request: Request, s, ev):
    """El padrón del afiliado con sesión vigente, o None."""
    ses = sesion_actual(request, "fiesta")
    if not ses or not ev:
        return None
    try:
        padron_id = int(ses.get("ident") or 0)
    except ValueError:
        return None
    p = s.get(db.FiestaPadron, padron_id) if padron_id else None
    return p if p and p.evento_id == ev.id and p.activo else None


def _fiesta_exigir_afiliado(request: Request, s, ev):
    p = _fiesta_afiliado(request, s, ev)
    if not p:
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar con tu legajo y DNI.")
    return p


def _fiesta_operador(request: Request, s, ev, admin: bool = False, pendiente_ok: bool = False):
    """El operador del sindicato con sesión vigente. 401 sin sesión; 403 si la
    ruta es solo del rol admin o si todavía tiene que elegir su clave."""
    ses = sesion_actual(request, "fiesta_op")
    op = s.get(db.FiestaOperador, int(ses.get("uid") or 0)) if ses else None
    if not op or not op.activo or op.evento_id != ev.id:
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    if op.debe_cambiar_clave and not pendiente_ok:
        raise HTTPException(403, "Elegí tu clave antes de seguir.")
    if admin and op.rol != "admin":
        raise HTTPException(403, "Esta acción es del administrador de la fiesta.")
    return op


def _fiesta_autorizar_admin(request: Request) -> None:
    """Para las rutas async que leen un archivo: se autoriza ANTES de leerlo."""
    with db.get_session() as s:
        _fiesta_operador(request, s, _fiesta_evento_o_404(s), admin=True)


def _fiesta_url_pago(r) -> str:
    """A dónde vuelve «Pagar ahora» de una reserva pendiente."""
    if r.estado != "pendiente":
        return ""
    if mercadopago.modo() == "mock":
        return f"/fiesta/mp-simulado/{r.id}"
    if r.mp_init_point:
        return r.mp_init_point
    # Sin el checkout guardado (reservas de antes): se reconstruye con el id.
    return (f"https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id={r.mp_preference_id}"
            if r.mp_preference_id else "")


def _fiesta_reserva_publica(r, ev) -> dict:
    d = db.fiesta_reserva_dict(r, ev)
    d["vence_en"] = fiesta.segundos_restantes(r.vence) if r.estado == "pendiente" else 0
    d["url_entrada"] = f"/fiesta/entrada/{r.id}" if r.estado == "pagada" else ""
    d["url_pago"] = _fiesta_url_pago(r)
    d["init_point"] = d["url_pago"]          # el JS acepta los dos nombres
    d.pop("emitida_por", None)
    d.pop("sobrecupo", None)
    d.pop("nota", None)
    return d


def _fiesta_procesar_pago(s, pago: dict) -> dict:
    """UN solo camino para el webhook y para el checkout simulado: ubica la
    reserva por `external_reference` y la manda a db.fiesta_aplicar_pago."""
    # Una reserva de un evento del módulo Eventos (con sindicato) no se toma por
    # acá: su aviso llega por /api/eventos/mp/webhook/{sindicato_id}.
    return _ev_procesar_pago(s, pago, None)


# ---------- Afiliado: páginas ----------
@app.get("/fiesta", response_class=HTMLResponse)
def fiesta_afiliado_pagina(request: Request):
    _exigir_landing()
    with db.get_session() as s:
        ev = db.fiesta_evento_activo(s)
        evento = db.fiesta_evento_dict(s, ev) if ev else None
        p = _fiesta_afiliado(request, s, ev)
        sesion = {"nombre": p.nombre, "legajo": p.legajo, "padron_id": p.id} if p else None
    return templates.TemplateResponse("fiesta_afiliado.html", {
        "request": request, "hay_evento": bool(ev), "evento": evento, "sesion": sesion,
        "mp_modo": mercadopago.modo()})


@app.get("/fiesta/pago/vuelta")
def fiesta_pago_vuelta(reserva: int = 0, estado: str = ""):
    """back_url de MercadoPago: la pantalla del afiliado confirma por polling."""
    _exigir_landing()
    return RedirectResponse(f"/fiesta#reserva-{int(reserva)}" if reserva > 0 else "/fiesta",
                            status_code=303)


@app.get("/fiesta/foto/{evento_id}")
def fiesta_foto(evento_id: int):
    _exigir_landing()
    with db.get_session() as s:
        # Solo los eventos de la herramienta (sin sindicato): la foto de un evento
        # del módulo se sirve por /eventos/foto, con sus reglas de borrador.
        dueno = s.exec(select(db.FiestaEvento.sindicato_id).where(db.FiestaEvento.id == evento_id)).all()
        if not dueno or dueno[0] is not None or not db.fiesta_tiene_foto(s, evento_id):
            raise HTTPException(404, "Sin foto")
        e = s.get(db.FiestaEvento, evento_id)
        return BinResponse(content=e.foto_datos, media_type=e.foto_mime or "image/webp",
                           headers={"Cache-Control": "private, max-age=60"})


def _fiesta_entrada_de(request: Request, s, reserva_id: int, t: str = ""):
    """(evento, reserva) si quien pide puede ver esa entrada: el afiliado dueño
    con su sesión, o quien trae el token de la reserva (las cortesías, que
    llegan por enlace). 404 si no."""
    r = s.get(db.FiestaReserva, reserva_id)
    ev = s.get(db.FiestaEvento, r.evento_id) if r else None
    if not r or not ev or ev.sindicato_id is not None:      # las del módulo van por /eventos
        raise HTTPException(404, "No existe esa entrada.")
    con_token = bool(t) and secrets.compare_digest(t.encode("utf-8"), r.token.encode("utf-8"))
    if not con_token:
        p = _fiesta_afiliado(request, s, ev)
        if not p or r.padron_id != p.id:
            raise HTTPException(404, "No existe esa entrada.")
    return ev, r


@app.get("/fiesta/entrada/{reserva_id}", response_class=HTMLResponse)
def fiesta_entrada_pagina(reserva_id: int, request: Request, t: str = ""):
    _exigir_landing()
    with db.get_session() as s:
        try:
            ev, r = _fiesta_entrada_de(request, s, reserva_id, t)
        except HTTPException:
            if not t and not sesion_actual(request, "fiesta"):
                return RedirectResponse("/fiesta", status_code=303)
            raise
        db.fiesta_vencer_pendientes(s, ev.id)
        s.refresh(r)
        if r.estado == "pendiente":
            return RedirectResponse(f"/fiesta#reserva-{r.id}", status_code=303)
        if r.estado != "pagada":
            raise HTTPException(404, "Esta entrada ya no está disponible.")
        evento = db.fiesta_evento_dict(s, ev)
        reserva = db.fiesta_reserva_dict(r, ev)
        habilitada, desde = fiesta.ventana_entrada(ev.fecha_hora, ev.horas_antes)
        ev_horas_antes = ev.horas_antes
        token = r.token
    base = _base_url(request)
    qr_texto, vence_en = "", 0
    if habilitada:
        codigo, vence_en = codigo_efimero(token)
        qr_texto = fiesta.contenido_qr(base, token, codigo)
    return templates.TemplateResponse("fiesta_entrada.html", {
        "request": request, "evento": evento, "reserva": reserva, "habilitada": habilitada,
        "entrada_desde": fiesta.fecha_texto(desde),
        "horas_antes": ev_horas_antes, "horas_texto": fiesta.horas_texto(ev_horas_antes), "qr_svg": qr_svg(qr_texto) if qr_texto else "",
        "qr_vence_en": vence_en, "filigrana": filigrana_svg("SUPARA", "#9a7d3e", "#efdfb4"),
        "url_renovar": f"{API_FIESTA}/entrada/{reserva_id}/qr" + (f"?t={t}" if t else ""),
        "url_verificar": qr_texto})


@app.get(API_FIESTA + "/entrada/{reserva_id}/qr")
def api_fiesta_entrada_qr(reserva_id: int, request: Request, t: str = ""):
    """Renovación del QR efímero (10 min): la pantalla lo pide antes de que venza."""
    _exigir_landing()
    with db.get_session() as s:
        ev, r = _fiesta_entrada_de(request, s, reserva_id, t)
        if r.estado != "pagada":
            raise ErrorApp("E-FIESTA-09")
        if not fiesta.ventana_entrada(ev.fecha_hora, ev.horas_antes)[0]:
            raise ErrorApp("E-FIESTA-06")
        token = r.token
    codigo, vence_en = codigo_efimero(token)
    texto = fiesta.contenido_qr(_base_url(request), token, codigo)
    return JSONResponse({"svg": qr_svg(texto), "vence_en": vence_en, "url_verificar": texto},
                        headers={"Cache-Control": "no-store"})


@app.get("/fiesta/e/{token}", response_class=HTMLResponse)
def fiesta_verificar(token: str, request: Request, k: str = ""):
    """Lo que abre cualquier lector de QR. Sin código, o con uno vencido o
    falso, no muestra a quién pertenece la entrada."""
    _exigir_landing()
    motivo, reserva = "", None
    with db.get_session() as s:
        ev = db.fiesta_evento_activo(s)
        r = s.exec(select(db.FiestaReserva).where(db.FiestaReserva.token == token)).first()
        if r is not None:
            dueno = s.get(db.FiestaEvento, r.evento_id, options=db._sin_bytes(db.FiestaEvento))
            if dueno is None or dueno.sindicato_id is not None:      # las del módulo van por /eventos
                r = None
        if ev is None and r is not None:
            ev = s.get(db.FiestaEvento, r.evento_id)
        evento = db.fiesta_evento_dict(s, ev) if ev else None
        marca = _ev_marca(s, ev) if ev else None
        if not k or not r or not verificar_codigo_efimero(token, k):
            motivo = "El código venció o no es válido: pedile a la persona que renueve su pantalla."
        elif r.estado != "pagada":
            motivo = "Esta entrada no está vigente."
        else:
            reserva = db.fiesta_reserva_dict(r)
    return templates.TemplateResponse("fiesta_verificar.html", {
        "request": request, "valido": reserva is not None, "motivo": motivo,
        "evento": evento, "reserva": reserva})


# ---------- Afiliado: API ----------
@app.post(API_FIESTA + "/entrar")
def api_fiesta_entrar(request: Request, datos: dict = Body(...)):
    """Legajo + DNI: los dos tienen que coincidir con el padrón (D1). El error
    no dice cuál de los dos está mal."""
    _exigir_landing()
    if _login_bloqueado(request, _intentos_fiesta):
        raise ErrorApp("E-REGISTRO-05")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        p = db.fiesta_padron_por_credenciales(s, ev.id, str(datos.get("legajo", "")),
                                              str(datos.get("dni", "")))
        if not p:
            _login_fallo(request, _intentos_fiesta)
            raise ErrorApp("E-FIESTA-01")
        _login_ok(request, _intentos_fiesta)
        resp = JSONResponse({"ok": True, "nombre": p.nombre})
        set_cookie_segura(resp, COOKIE_FIESTA, auth.crear_sesion("fiesta", p.id, ev.id, ident=str(p.id)))
    return resp


@app.post(API_FIESTA + "/salir")
def api_fiesta_salir():
    _exigir_landing()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_FIESTA)
    return resp


@app.get(API_FIESTA + "/estado")
def api_fiesta_estado(request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        p = _fiesta_exigir_afiliado(request, s, ev)
        db.fiesta_vencer_pendientes(s, ev.id)
        generales = db.fiesta_disponibles(s, ev)
        mias = min(db.fiesta_disponibles(s, ev, p.id), generales)
        reservas = [_fiesta_reserva_publica(r, ev)
                    for r in db.fiesta_reservas_del_padron(s, ev.id, p.id)]
        return JSONResponse({"evento": db.fiesta_evento_dict(s, ev),
                             "afiliado": {"nombre": p.nombre, "legajo": p.legajo},
                             "disponibles_generales": generales, "disponibles_mias": mias,
                             "reservas": reservas, "mp_modo": mercadopago.modo()},
                            headers={"Cache-Control": "no-store"})


@app.post(API_FIESTA + "/reservar")
def api_fiesta_reservar(request: Request, datos: dict = Body(...)):
    """Crea la reserva pendiente (descuenta cupo con el evento bloqueado) y el
    checkout de MercadoPago. Si MercadoPago no responde, la reserva se anula."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        p = _fiesta_exigir_afiliado(request, s, ev)
        if not mercadopago.habilitado():
            raise ErrorApp("E-FIESTA-05")
        r = db.fiesta_crear_reserva(s, ev, p, datos.get("cantidad"))
        reserva_id, titulo = r.id, f"{ev.nombre} ×{r.cantidad}"
        importe, vence = r.importe, fiesta.vence_iso_con_zona(r.vence)
        s.close()          # la conexión vuelve al pool antes de hablar con MercadoPago
    pref = mercadopago.crear_preferencia(reserva_id, titulo, importe, _base_url(request), vence)
    with db.get_session() as s:
        r = s.get(db.FiestaReserva, reserva_id)
        if not pref:
            db.fiesta_anular_reserva(s, r)
            raise ErrorApp("E-FIESTA-04")
        r.mp_preference_id = pref["id"]
        r.mp_init_point = pref["init_point"]
        s.add(r)
        s.commit()
        return {"reserva_id": r.id, "init_point": pref["init_point"]}


def _fiesta_reserva_del_afiliado(request: Request, s, reserva_id: int):
    ev = _fiesta_evento_o_404(s)
    p = _fiesta_exigir_afiliado(request, s, ev)
    db.fiesta_vencer_pendientes(s, ev.id)
    r = s.get(db.FiestaReserva, reserva_id)
    if not r or r.padron_id != p.id:
        raise HTTPException(404, "No existe esa reserva.")
    return ev, r


@app.get(API_FIESTA + "/reserva/{reserva_id}")
def api_fiesta_reserva(reserva_id: int, request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    with db.get_session() as s:
        ev, r = _fiesta_reserva_del_afiliado(request, s, reserva_id)
        return JSONResponse(_fiesta_reserva_publica(r, ev), headers={"Cache-Control": "no-store"})


@app.post(API_FIESTA + "/reserva/{reserva_id}/anular")
def api_fiesta_reserva_anular(reserva_id: int, request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    with db.get_session() as s:
        ev, r = _fiesta_reserva_del_afiliado(request, s, reserva_id)
        if r.estado != "pendiente":
            raise HTTPException(409, "Solo se puede anular una reserva pendiente de pago.")
        db.fiesta_anular_reserva(s, r)
        return {"ok": True}


# ---------- MercadoPago: checkout simulado y webhook ----------
def _fiesta_exigir_mock():
    if mercadopago.modo() != "mock":
        raise HTTPException(404, "No existe")


@app.get("/fiesta/mp-simulado/{reserva_id}", response_class=HTMLResponse)
def fiesta_mp_simulado_pagina(reserva_id: int, request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    _fiesta_exigir_mock()
    with db.get_session() as s:
        ev, r = _fiesta_reserva_del_afiliado(request, s, reserva_id)
        evento = db.fiesta_evento_dict(s, ev)
        reserva = {"id": r.id, "numero": fiesta.numero_reserva(r.id), "nombre": r.nombre,
                   "cantidad": r.cantidad, "importe": r.importe}
    return templates.TemplateResponse("fiesta_mp_simulado.html", {
        "request": request, "evento": evento, "reserva": reserva,
        "importe_texto": formato_ar.pesos(reserva["importe"])})


_MOCK_RESULTADOS = {"approved": "approved", "rejected": "rejected", "pending": "in_process",
                    "aprobar": "approved", "rechazar": "rejected", "pendiente": "in_process"}


@app.post(API_FIESTA + "/mp-simulado/{reserva_id}")
def api_fiesta_mp_simulado(reserva_id: int, request: Request, datos: dict = Body(...)):
    """El resultado que 'eligió' la persona en la página simulada, aplicado por
    el MISMO camino que el webhook. Solo con MP_MOCK=1."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta")
    _fiesta_exigir_mock()
    status = _MOCK_RESULTADOS.get(str(datos.get("resultado", "")))
    if not status:
        raise HTTPException(400, "Elegí aprobar, rechazar o dejar pendiente.")
    with db.get_session() as s:
        ev, r = _fiesta_reserva_del_afiliado(request, s, reserva_id)
        n = s.exec(select(db.FiestaAvisoPago).where(
            db.FiestaAvisoPago.mp_payment_id.like(f"MOCK-{r.id}-%"))).all()
        pago = mercadopago.registrar_pago_mock(f"MOCK-{r.id}-{len(n) + 1}", status, r.id, r.importe)
        res = _fiesta_procesar_pago(s, pago)
    return {"ok": True, "estado": res.get("estado"), "resultado": res.get("resultado"),
            "vuelta": f"/fiesta#reserva-{reserva_id}"}


@app.post(API_FIESTA + "/mp/webhook")
async def api_fiesta_mp_webhook(request: Request):
    """Aviso de MercadoPago. Firma inválida (o sin clave configurada) -> 401:
    falla cerrado. Otro tipo de aviso -> 200 y nada. Se confirma el pago
    consultando a MercadoPago (nunca se le cree al cuerpo del aviso)."""
    _exigir_landing()
    q = request.query_params
    data_id = q.get("data.id") or q.get("id") or ""
    if not data_id:
        try:
            data_id = str(((await request.json()).get("data") or {}).get("id") or "")
        except Exception:
            data_id = ""
    firma_ok = mercadopago.validar_firma(request.headers.get("x-signature", ""),
                                         request.headers.get("x-request-id", ""),
                                         data_id, os.getenv("MP_WEBHOOK_SECRET", "").strip())
    if not firma_ok:
        raise HTTPException(401, "Firma inválida.")
    if (q.get("type") or q.get("topic") or "") != "payment":
        return {"ok": True, "ignorado": True}

    def _trabajo():
        pago = mercadopago.obtener_pago(data_id)
        if pago is None:
            return None
        with db.get_session() as s:
            return _fiesta_procesar_pago(s, pago)
    res = await run_in_threadpool(_trabajo)
    if res is None:
        # No se pudo confirmar con MercadoPago: un 503 hace que reintente.
        return JSONResponse({"ok": False, "detail": "No se pudo consultar el pago."}, status_code=503)
    return {"ok": True, "resultado": res.get("resultado")}


# ---------- Sindicato: páginas y sesión ----------
@app.get("/fiesta/sindicato", response_class=HTMLResponse)
def fiesta_sindicato_pagina(request: Request):
    _exigir_landing()
    with db.get_session() as s:
        ev = db.fiesta_evento_activo(s)
        evento = db.fiesta_evento_dict(s, ev) if ev else None
        operador = None
        ses = sesion_actual(request, "fiesta_op")
        op = s.get(db.FiestaOperador, int(ses.get("uid") or 0)) if ses and ev else None
        if op and op.activo and op.evento_id == ev.id:
            operador = {"usuario": op.usuario, "nombre": op.nombre, "rol": op.rol,
                        "debe_cambiar_clave": op.debe_cambiar_clave}
    return templates.TemplateResponse("fiesta_sindicato.html", {
        "request": request, "evento": evento, "operador": operador, "mp_modo": mercadopago.modo()})


@app.post(API_FIESTA_SIND + "/entrar")
def api_fiesta_sind_entrar(request: Request, datos: dict = Body(...)):
    _exigir_landing()
    if _login_bloqueado(request, _intentos_fiesta_op):
        raise ErrorApp("E-REGISTRO-05")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = db.fiesta_operador_por_usuario(s, ev.id, str(datos.get("usuario", "")))
        # Con usuario inexistente se verifica igual contra un hash de relleno: el
        # tiempo de respuesta no revela si el usuario existe.
        hash_a_probar = op.clave_hash if op else _HASH_RELLENO_FIESTA
        clave_ok = auth.verificar_clave(str(datos.get("clave", "")).strip(), hash_a_probar)
        if not op or not op.activo or not clave_ok:
            _login_fallo(request, _intentos_fiesta_op)
            raise ErrorApp("E-FIESTA-10")
        _login_ok(request, _intentos_fiesta_op)
        resp = JSONResponse({"ok": True, "rol": op.rol, "nombre": op.nombre,
                             "debe_cambiar_clave": op.debe_cambiar_clave})
        set_cookie_segura(resp, COOKIE_FIESTA_OP,
                          auth.crear_sesion("fiesta_op", op.id, ev.id, ident=op.usuario))
    return resp


@app.post(API_FIESTA_SIND + "/salir")
def api_fiesta_sind_salir():
    _exigir_landing()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_FIESTA_OP)
    return resp


@app.post(API_FIESTA_SIND + "/clave")
def api_fiesta_sind_clave(request: Request, datos: dict = Body(...)):
    """Cambio de clave propio (también el primer ingreso con la transitoria)."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    actual, nueva, repetir = (str(datos.get(k, "")).strip() for k in ("actual", "nueva", "repetir"))
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = _fiesta_operador(request, s, ev, pendiente_ok=True)
        if not auth.verificar_clave(actual, op.clave_hash):
            raise HTTPException(400, "La clave actual no es correcta.")
        if len(nueva) < CLAVE_MINIMA_FIESTA:
            raise HTTPException(400, f"La clave nueva tiene que tener al menos {CLAVE_MINIMA_FIESTA} caracteres.")
        if nueva != repetir:
            raise HTTPException(400, "Las dos claves nuevas no coinciden.")
        if nueva == actual:
            raise HTTPException(400, "La clave nueva tiene que ser distinta de la actual.")
        op.clave_hash, op.debe_cambiar_clave = auth.hashear_clave(nueva), False
        s.add(op)
        s.commit()
    return {"ok": True}


# ---------- Sindicato: panel ----------
@app.get(API_FIESTA_SIND + "/resumen")
def api_fiesta_sind_resumen(request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = _fiesta_operador(request, s, ev)
        return JSONResponse({"evento": db.fiesta_evento_dict(s, ev),
                             "contadores": db.fiesta_contadores(s, ev),
                             "mp_modo": mercadopago.modo(), "rol": op.rol},
                            headers={"Cache-Control": "no-store"})


def _fiesta_reserva_sindicato(r, base: str = "") -> dict:
    d = db.fiesta_reserva_dict(r)
    d["url_entrada"] = f"{base}/fiesta/entrada/{r.id}?t={r.token}" if r.estado == "pagada" else ""
    return d


@app.get(API_FIESTA_SIND + "/reservas")
def api_fiesta_sind_reservas(request: Request, estado: str = "", tipo: str = "", q: str = "",
                             ingreso: str = "todas"):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        filas = db.fiesta_listar_reservas(s, ev.id, estado, tipo, q, ingreso)
        return JSONResponse({"reservas": [_fiesta_reserva_sindicato(r) for r in filas[:1000]],
                             "total": len(filas)}, headers={"Cache-Control": "no-store"})


@app.post(API_FIESTA_SIND + "/reserva/{reserva_id}/anular")
def api_fiesta_sind_reserva_anular(reserva_id: int, request: Request):
    """Anula una pendiente o una cortesía (devuelven el cupo). Una pagada por
    MercadoPago no se anula acá: se devuelve en MercadoPago."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        r = s.get(db.FiestaReserva, reserva_id)
        if not r or r.evento_id != ev.id:
            raise HTTPException(404, "No existe esa reserva.")
        if not (r.estado == "pendiente" or (r.tipo == "cortesia" and r.estado == "pagada")):
            raise HTTPException(409, "Solo se anula una reserva pendiente o una cortesía. "
                                     "Un pago hecho se devuelve desde MercadoPago.")
        db.fiesta_anular_reserva(s, r)
        return {"ok": True}


@app.post(API_FIESTA_SIND + "/reserva/{reserva_id}/nota")
def api_fiesta_sind_reserva_nota(reserva_id: int, request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        r = s.get(db.FiestaReserva, reserva_id)
        if not r or r.evento_id != ev.id:
            raise HTTPException(404, "No existe esa reserva.")
        r.nota = fiesta.sin_control(datos.get("nota"), 500)
        s.add(r)
        s.commit()
        return {"ok": True}


def _csv_seguro(valor) -> str:
    """Una celda que Excel no pueda tomar por fórmula (=, +, -, @)."""
    txt = str(valor if valor is not None else "")
    return "'" + txt if txt[:1] in ("=", "+", "-", "@") else txt


@app.get("/fiesta/sindicato/reservas.csv")
def fiesta_sind_reservas_csv(request: Request, estado: str = "", tipo: str = "", q: str = "",
                             ingreso: str = "todas"):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    import csv as _csv
    import io as _io
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        filas = db.fiesta_listar_reservas(s, ev.id, estado, tipo, q, ingreso)
        buf = _io.StringIO()
        w = _csv.writer(buf, delimiter=";")
        w.writerow(["Reserva", "Tipo", "Nombre", "Legajo", "DNI", "Cantidad", "Importe", "Estado",
                    "Creada", "Pagada", "Ingresados", "Ultimo ingreso", "Sobrecupo", "Nota"])
        for r in filas:
            w.writerow([fiesta.numero_reserva(r.id), r.tipo, _csv_seguro(r.nombre), _csv_seguro(r.legajo),
                        r.dni, r.cantidad, r.importe, r.estado, r.creada, r.pagada_en, r.ingresados,
                        r.ultimo_ingreso, "si" if r.sobrecupo else "", _csv_seguro(r.nota)])
    return BinResponse(content=("﻿" + buf.getvalue()).encode("utf-8"),
                       media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": 'attachment; filename="reservas-fiesta.csv"'})


# ---------- Sindicato: padrón ----------
def _fiesta_padron_dict(p) -> dict:
    return {"id": p.id, "legajo": p.legajo, "dni": p.dni, "nombre": p.nombre, "mail": p.mail,
            "activo": p.activo}


@app.get(API_FIESTA_SIND + "/padron")
def api_fiesta_sind_padron(request: Request, q: str = ""):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        cond = [db.FiestaPadron.evento_id == ev.id]
        q = fiesta.sin_control(q, 100)
        if q:
            patron = f"%{q}%"
            cond.append(db.or_(db.FiestaPadron.nombre.ilike(patron), db.FiestaPadron.legajo.ilike(patron),
                               db.FiestaPadron.dni.like(f"%{fiesta.normalizar_dni(q) or q}%")))
        filas = s.exec(select(db.FiestaPadron).where(*cond).order_by(db.FiestaPadron.nombre)
                       .limit(300)).all()
        total = s.exec(select(_sa_func.count()).select_from(db.FiestaPadron)
                       .where(db.FiestaPadron.evento_id == ev.id)).one()
        return JSONResponse({"padron": [_fiesta_padron_dict(p) for p in filas], "total": total})


@app.post(API_FIESTA_SIND + "/padron")
def api_fiesta_sind_padron_alta(request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    _fiesta_autorizar_admin(request)       # primero quién es; después qué mandó
    legajo = fiesta.normalizar_legajo(datos.get("legajo"))
    dni, nombre = fiesta.normalizar_dni(datos.get("dni")), fiesta.sin_control(datos.get("nombre"), 200)
    mail = fiesta.sin_control(datos.get("mail"), 200)
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        motivo = fiesta.validar_fila(legajo, dni, nombre, mail)
        if motivo:
            raise ErrorApp("E-FIESTA-11", motivo)
        r = db.fiesta_cargar_padron(s, ev.id, [{"legajo": legajo, "dni": dni, "nombre": nombre, "mail": mail}])
        return {"ok": True, **r}


def _fiesta_decodificar_csv(datos: bytes) -> str:
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("latin-1")


@app.post(API_FIESTA_SIND + "/padron/csv")
async def api_fiesta_sind_padron_csv(request: Request, archivo: UploadFile = File(...),
                                     confirmar: str = Form("")):
    """Ensayo por defecto (muestra qué se cargaría y las filas con error);
    con confirmar=1 escribe. Las filas buenas entran aunque otras fallen."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    await run_in_threadpool(_fiesta_autorizar_admin, request)
    datos = await archivo.read(FIESTA_TOPE_CSV_BYTES + 1)
    if len(datos) > FIESTA_TOPE_CSV_BYTES:
        raise HTTPException(413, "El archivo pesa más de 2 MB.")
    parseo = fiesta.parsear_padron(_fiesta_decodificar_csv(datos))

    def _trabajo():
        with db.get_session() as s:
            ev = _fiesta_evento_o_404(s)
            _fiesta_operador(request, s, ev, admin=True)
            existentes = set(s.exec(select(db.FiestaPadron.legajo).where(
                db.FiestaPadron.evento_id == ev.id)).all())
            nuevos = sum(1 for f in parseo["filas"] if f["legajo"] not in existentes)
            salida = {"ensayo": confirmar != "1", "filas": len(parseo["filas"]), "nuevos": nuevos,
                      "actualizados": len(parseo["filas"]) - nuevos, "errores": parseo["errores"],
                      "muestra": parseo["filas"][:20]}
            if confirmar == "1":
                db.fiesta_cargar_padron(s, ev.id, parseo["filas"])
            return salida
    return await run_in_threadpool(_trabajo)


@app.post(API_FIESTA_SIND + "/padron/{padron_id}/activo")
def api_fiesta_sind_padron_activo(padron_id: int, request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        p = s.get(db.FiestaPadron, padron_id)
        if not p or p.evento_id != ev.id:
            raise HTTPException(404, "No existe esa persona en el padrón.")
        p.activo = bool(datos.get("activo"))
        s.add(p)
        s.commit()
        return {"ok": True, "activo": p.activo}


# ---------- Sindicato: cortesías ----------
@app.post(API_FIESTA_SIND + "/cortesia")
def api_fiesta_sind_cortesia(request: Request, datos: dict = Body(...)):
    """Entrada a nombre de una persona (D7): sin pago, descuenta del tope general.
    Si se da un mail y el canal está prendido, se le manda el enlace."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    _fiesta_autorizar_admin(request)       # primero quién es; después qué mandó
    nombre = fiesta.sin_control(datos.get("nombre"), 200)
    dni = fiesta.normalizar_dni(datos.get("dni"))
    mail = fiesta.sin_control(datos.get("mail"), 200)
    if not nombre:
        raise HTTPException(400, "Falta el nombre.")
    if not fiesta.dni_valido(dni):
        raise HTTPException(400, "El DNI tiene que tener 7 u 8 dígitos.")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = _fiesta_operador(request, s, ev, admin=True)
        r = db.fiesta_crear_cortesia(s, ev, nombre, dni, datos.get("cantidad") or 1,
                                     fiesta.sin_control(datos.get("leyenda"), 100), op.usuario)
        url = f"{_base_url(request)}/fiesta/entrada/{r.id}?t={r.token}"
        reserva_id, cantidad = r.id, r.cantidad
        titulo, cuando, lugar, horas = ev.nombre, fiesta.fecha_texto(ev.fecha_hora), ev.lugar, ev.horas_antes
        s.close()          # el mail sale con la conexión ya devuelta al pool
    enviado = False
    if mail and correo.habilitado():
        enviado = correo.enviar(
            mail, f"Tu entrada: {titulo}",
            f"Hola {nombre}, esta es tu entrada para {titulo} ({cuando}"
            f", {lugar}), para {cantidad} persona(s).\n\n{url}\n\n"
            f"Se habilita {horas} horas antes del evento. Mostrá el código QR en la puerta.")
    return {"reserva_id": reserva_id, "url_entrada": url, "mail_enviado": enviado}


# ---------- Sindicato: configuración ----------
@app.get(API_FIESTA_SIND + "/configuracion")
def api_fiesta_sind_config(request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        return {"evento": db.fiesta_evento_dict(s, ev), "mp_modo": mercadopago.modo(),
                "mp_faltantes": mercadopago.faltantes()}


def _fiesta_entero(datos: dict, clave: str, minimo: int, maximo: int, que: str) -> int:
    try:
        n = int(datos.get(clave))
    except (TypeError, ValueError, OverflowError):      # Infinity, NaN, 1e999, texto, lista...
        raise HTTPException(400, f"{que}: poné un número.")
    if not minimo <= n <= maximo:
        raise HTTPException(400, f"{que}: tiene que estar entre {minimo} y {maximo}.")
    return n


def _fiesta_exigir_importe_que_entra(precio: int, tope_por_afiliado: int) -> None:
    """El importe de una reserva (precio × entradas, hasta el tope por afiliado)
    se guarda en un INTEGER de Postgres: una configuración que no cabe se rechaza
    al guardarla y no al primer afiliado que reserva."""
    if precio * tope_por_afiliado > fiesta.IMPORTE_MAX:
        raise HTTPException(400, "El precio por el tope por afiliado pasa de 2.147.483.647: "
                                 "bajá el precio o el tope por afiliado.")


@app.post(API_FIESTA_SIND + "/configuracion")
def api_fiesta_sind_config_guardar(request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    _fiesta_autorizar_admin(request)       # primero quién es; después qué mandó
    nombre, lugar = fiesta.sin_control(datos.get("nombre"), 200), fiesta.sin_control(datos.get("lugar"), 200)
    if not nombre:
        raise HTTPException(400, "Falta el nombre de la fiesta.")
    fecha_hora = str(datos.get("fecha_hora", "")).strip().replace(" ", "T")
    if not fiesta.parsear(fecha_hora):
        raise HTTPException(400, "La fecha y hora no se entienden (AAAA-MM-DDTHH:MM).")
    valores = {
        "precio": _fiesta_entero(datos, "precio", 1, 100_000_000, "El precio"),
        "tope_por_afiliado": _fiesta_entero(datos, "tope_por_afiliado", 1, 100, "El tope por afiliado"),
        "tope_general": _fiesta_entero(datos, "tope_general", 1, 100_000, "El tope general"),
        "horas_antes": _fiesta_entero(datos, "horas_antes", 0, 720, "Las horas antes"),
        "minutos_vencimiento": _fiesta_entero(datos, "minutos_vencimiento", 1, 1440, "El vencimiento"),
    }
    _fiesta_exigir_importe_que_entra(valores["precio"], valores["tope_por_afiliado"])
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        ev.nombre, ev.lugar, ev.fecha_hora = nombre, lugar, fecha_hora
        ev.direccion = fiesta.sin_control(datos.get("direccion"), 200)
        ev.leyenda_ticket = fiesta.sin_control(datos.get("leyenda_ticket"), 500)
        ev.leyenda_cortesia = (fiesta.sin_control(datos.get("leyenda_cortesia"), 100)
                               or fiesta.LEYENDA_CORTESIA)
        for k, v in valores.items():
            setattr(ev, k, v)
        s.add(ev)
        s.commit()
        return {"ok": True, "evento": db.fiesta_evento_dict(s, ev)}


@app.post(API_FIESTA_SIND + "/foto")
async def api_fiesta_sind_foto(request: Request, archivo: UploadFile = File(None),
                               quitar: str = Form("")):
    """Foto de fondo del evento: se achica como cualquier imagen publicada."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    await run_in_threadpool(_fiesta_autorizar_admin, request)
    datos = await archivo.read(imagenes.TOPE_ENTRADA + 1) if archivo is not None and archivo.filename else b""
    achicada = _achicar_o_error(datos, "publicacion", archivo.filename) if datos and quitar != "1" else None

    def _trabajo():
        with db.get_session() as s:
            ev = _fiesta_evento_o_404(s)
            _fiesta_operador(request, s, ev, admin=True)
            if quitar == "1":
                ev.foto_datos, ev.foto_mime = None, ""
            elif achicada:
                ev.foto_datos, ev.foto_mime = achicada["datos"], achicada["mime"]
            else:
                raise HTTPException(400, "Elegí una imagen.")
            s.add(ev)
            s.commit()
            return {"ok": True, "foto": db.fiesta_tiene_foto(s, ev.id)}
    return await run_in_threadpool(_trabajo)


# ---------- Sindicato: operadores ----------
def _fiesta_operador_dict(o) -> dict:
    return {"id": o.id, "usuario": o.usuario, "nombre": o.nombre, "rol": o.rol, "activo": o.activo,
            "debe_cambiar_clave": o.debe_cambiar_clave}


@app.get(API_FIESTA_SIND + "/operadores")
def api_fiesta_sind_operadores(request: Request):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        filas = s.exec(select(db.FiestaOperador).where(db.FiestaOperador.evento_id == ev.id)
                       .order_by(db.FiestaOperador.usuario)).all()
        return {"operadores": [_fiesta_operador_dict(o) for o in filas]}


@app.post(API_FIESTA_SIND + "/operador")
def api_fiesta_sind_operador_alta(request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    _fiesta_autorizar_admin(request)       # primero quién es; después qué mandó
    usuario = str(datos.get("usuario", "")).strip().lower()
    rol, clave = str(datos.get("rol", "")), str(datos.get("clave_inicial", ""))
    if not _RE_USUARIO_FIESTA.match(usuario):
        raise HTTPException(400, "El usuario: 3 a 30 letras minúsculas, números, punto, guion o guion bajo.")
    if rol not in fiesta.ROLES:
        raise HTTPException(400, "El rol es admin o puerta.")
    if len(clave) < CLAVE_INICIAL_MINIMA_FIESTA:
        raise HTTPException(400, f"La clave inicial tiene que tener al menos {CLAVE_INICIAL_MINIMA_FIESTA} caracteres.")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev, admin=True)
        if db.fiesta_operador_por_usuario(s, ev.id, usuario):
            raise HTTPException(409, "Ese usuario ya existe.")
        o = db.FiestaOperador(evento_id=ev.id, usuario=usuario, rol=rol,
                              nombre=fiesta.sin_control(datos.get("nombre"), 100) or usuario,
                              clave_hash=auth.hashear_clave(clave), debe_cambiar_clave=True)
        s.add(o)
        s.commit()
        return {"ok": True, "operador": _fiesta_operador_dict(o)}


@app.post(API_FIESTA_SIND + "/operador/{operador_id}/activo")
def api_fiesta_sind_operador_activo(operador_id: int, request: Request, datos: dict = Body(...)):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        yo = _fiesta_operador(request, s, ev, admin=True)
        o = s.get(db.FiestaOperador, operador_id)
        if not o or o.evento_id != ev.id:
            raise HTTPException(404, "No existe ese usuario.")
        activo = bool(datos.get("activo"))
        if o.id == yo.id and not activo:
            raise HTTPException(409, "No podés desactivarte a vos mismo.")
        o.activo = activo
        s.add(o)
        s.commit()
        return {"ok": True, "activo": o.activo}


@app.post(API_FIESTA_SIND + "/operador/{operador_id}/restablecer")
def api_fiesta_sind_operador_restablecer(operador_id: int, request: Request):
    """Clave transitoria al azar, que se muestra UNA vez y obliga a elegir otra."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        yo = _fiesta_operador(request, s, ev, admin=True)
        o = s.get(db.FiestaOperador, operador_id)
        if not o or o.evento_id != ev.id:
            raise HTTPException(404, "No existe ese usuario.")
        if o.id == yo.id:
            raise HTTPException(409, "Tu clave se cambia desde «Cambiar mi clave».")
        clave = secrets.token_urlsafe(8)
        o.clave_hash, o.debe_cambiar_clave = auth.hashear_clave(clave), True
        s.add(o)
        s.commit()
        return JSONResponse({"ok": True, "clave": clave}, headers={"Cache-Control": "no-store"})


# ---------- Sindicato: puerta ----------
@app.post(API_FIESTA_SIND + "/ingreso/qr")
def api_fiesta_sind_ingreso_qr(request: Request, datos: dict = Body(...)):
    """Lo que leyó el escáner. `token` y `k` (o `texto`, la URL entera del QR).
    Sin `cantidad` registra a todos los que faltan; con `cantidad`, solo esas
    personas. Con `solo_verificar` no registra nada: devuelve cómo está."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    token, k = str(datos.get("token", "")).strip(), str(datos.get("k", "")).strip()
    if not token and datos.get("texto"):
        token, k = fiesta.leer_qr(str(datos["texto"]))
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = _fiesta_operador(request, s, ev)
        r = s.exec(select(db.FiestaReserva).where(
            db.FiestaReserva.token == token, db.FiestaReserva.evento_id == ev.id)).first() if token else None
        if not r:
            raise HTTPException(404, "Esa entrada no existe.")
        if not verificar_codigo_efimero(token, k):
            raise ErrorApp("E-FIESTA-07")
        if r.estado != "pagada":
            raise ErrorApp("E-FIESTA-09")
        if datos.get("solo_verificar"):
            return {"ok": True, "registrado": False, "reserva": db.fiesta_reserva_dict(r),
                    "ya_ingresados": r.ingresados, "faltan": r.cantidad - r.ingresados}
        res = db.fiesta_registrar_ingreso(s, r.id, datos.get("cantidad"), "qr", op.usuario)
        return {"ok": True, "registrado": True, **res}


@app.post(API_FIESTA_SIND + "/ingreso/documento")
def api_fiesta_sind_ingreso_documento(request: Request, datos: dict = Body(...)):
    """Ingreso alternativo (D8): se busca a la persona, se confirma con su
    documento y se anota el motivo, quién lo hizo y cuándo."""
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    motivo = fiesta.sin_control(datos.get("motivo"), 300)
    if not motivo:
        raise HTTPException(400, "Escribí el motivo del ingreso (por ejemplo: perdió el teléfono).")
    try:
        reserva_id = int(datos.get("reserva_id"))
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(400, "Falta la reserva.")
    _id_valido(reserva_id, "No existe esa reserva.")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = _fiesta_operador(request, s, ev)
        r = s.get(db.FiestaReserva, reserva_id)
        if not r or r.evento_id != ev.id:
            raise HTTPException(404, "No existe esa reserva.")
        res = db.fiesta_registrar_ingreso(s, r.id, datos.get("cantidad"), "documento", op.usuario, motivo[:300])
        return {"ok": True, **res}


@app.get(API_FIESTA_SIND + "/buscar")
def api_fiesta_sind_buscar(request: Request, q: str = ""):
    _exigir_landing()
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        _fiesta_operador(request, s, ev)
        filas = db.fiesta_buscar_para_puerta(s, ev.id, q)
        return JSONResponse({"reservas": [db.fiesta_reserva_dict(r) for r in filas]},
                            headers={"Cache-Control": "no-store"})


# ---------- Arranque (Herramientas de /entornos, con pase) ----------
API_FIESTA_ARRANQUE = "/api/entornos/herramientas/fiesta"


@app.get(API_FIESTA_ARRANQUE + "/estado")
def api_fiesta_arranque_estado(request: Request):
    _exigir_herramientas(request)
    with db.get_session() as s:
        ev = db.fiesta_evento_activo(s)
        return {"hay_evento": bool(ev),
                "hay_admin": bool(ev) and db.fiesta_hay_admin(s, ev.id),
                "administradores": db.fiesta_usuarios_admin(s, ev.id) if ev else [],
                "evento": db.fiesta_evento_dict(s, ev) if ev else None,
                "mp_modo": mercadopago.modo(), "mp_faltantes": mercadopago.faltantes(),
                "contadores": db.fiesta_contadores(s, ev) if ev else None}


@app.post(API_FIESTA_ARRANQUE + "/restablecer-admin")
def api_fiesta_restablecer_admin(request: Request, datos: dict = Body(...)):
    """La salida para el primer administrador que no puede entrar (clave mal
    tipeada en el arranque, olvidada): quien tiene el pase de /entornos le pone
    una clave transitoria nueva, que obliga a elegir una propia al entrar. Si el
    usuario no existe, se crea como admin. Nunca toca a un operador `puerta`
    existente: esos los restablece el admin desde la app."""
    quien = _exigir_herramientas(request)
    usuario = str(datos.get("usuario", "")).strip().lower()
    clave = str(datos.get("clave_inicial", "")).strip()
    if not _RE_USUARIO_FIESTA.match(usuario):
        raise HTTPException(400, "El usuario: 3 a 30 letras minúsculas, números, punto, guion o guion bajo.")
    if len(clave) < CLAVE_INICIAL_MINIMA_FIESTA:
        raise HTTPException(400, f"La clave tiene que tener al menos {CLAVE_INICIAL_MINIMA_FIESTA} caracteres.")
    with db.get_session() as s:
        ev = _fiesta_evento_o_404(s)
        op = db.fiesta_operador_por_usuario(s, ev.id, usuario)
        if op and op.rol != "admin":
            raise HTTPException(409, "Ese usuario no es administrador: lo restablece el admin desde la app.")
        if not op:
            op = db.FiestaOperador(evento_id=ev.id, usuario=usuario, rol="admin", nombre=usuario)
        op.clave_hash, op.debe_cambiar_clave, op.activo = auth.hashear_clave(clave), True, True
        s.add(op)
        s.commit()
        log.info("fiesta: clave del admin %s restablecida desde /entornos por %s", usuario, quien)
    return {"ok": True, "usuario": usuario}


@app.post(API_FIESTA_ARRANQUE + "/arranque")
def api_fiesta_arranque(request: Request, datos: dict = Body(...)):
    """Crea el evento y el primer administrador cuando todavía no hay ninguno.
    Con evento y admin ya creados no hace nada (409): se cambia desde la app."""
    _exigir_herramientas(request)
    usuario = str(datos.get("usuario", "")).strip().lower()
    # Sin espacios en las puntas, como la recorta el login: el teclado del
    # celular suele pegar un espacio al aceptar una sugerencia.
    clave = str(datos.get("clave_inicial", "")).strip()
    if not _RE_USUARIO_FIESTA.match(usuario):
        raise HTTPException(400, "El usuario: 3 a 30 letras minúsculas, números, punto, guion o guion bajo.")
    if len(clave) < CLAVE_INICIAL_MINIMA_FIESTA:
        raise HTTPException(400, f"La clave inicial tiene que tener al menos {CLAVE_INICIAL_MINIMA_FIESTA} caracteres.")
    with db.get_session() as s:
        ev = db.fiesta_evento_activo(s)
        if ev and db.fiesta_hay_admin(s, ev.id):
            raise HTTPException(409, "La fiesta ya está armada: se configura desde la app del sindicato.")
        if not ev:
            fecha_hora = str(datos.get("fecha_hora", "")).strip().replace(" ", "T")
            if not fiesta.sin_control(datos.get("nombre")) or not fiesta.parsear(fecha_hora):
                raise HTTPException(400, "Falta el nombre o la fecha y hora (AAAA-MM-DDTHH:MM).")
            ev = db.FiestaEvento(
                nombre=fiesta.sin_control(datos.get("nombre"), 200), fecha_hora=fecha_hora,
                lugar=fiesta.sin_control(datos.get("lugar"), 200),
                direccion=fiesta.sin_control(datos.get("direccion"), 200),
                precio=_fiesta_entero(datos, "precio", 1, 100_000_000, "El precio"),
                tope_por_afiliado=_fiesta_entero(datos, "tope_por_afiliado", 1, 100, "El tope por afiliado"),
                tope_general=_fiesta_entero(datos, "tope_general", 1, 100_000, "El tope general"))
            _fiesta_exigir_importe_que_entra(ev.precio, ev.tope_por_afiliado)
            s.add(ev)
            s.commit()
            s.refresh(ev)
        s.add(db.FiestaOperador(evento_id=ev.id, usuario=usuario, rol="admin",
                                nombre=fiesta.sin_control(datos.get("nombre_op"), 100) or usuario,
                                clave_hash=auth.hashear_clave(clave), debe_cambiar_clave=True))
        s.commit()
        return {"ok": True, "evento": db.fiesta_evento_dict(s, ev)}


# =====================================================================
# Eventos: la Fiesta generalizada por sindicato (PLAN_EVENTOS.md)
# =====================================================================
# Módulo `eventos` (opt-in), en TODOS los entornos (E16). Mismas tablas
# `Fiesta*`, mismo motor (fiesta.py) y mismo cobro (mercadopago.py) que la
# herramienta de /entornos; lo que cambia es que cada evento es de un sindicato
# (y a veces de una seccional) y que el cobro usa las credenciales CIFRADAS de
# ESE sindicato. Las rutas de la herramienta vieja (/fiesta*) no se tocan: sus
# eventos no tienen sindicato. Contrato de las rutas: docs/eventos/API.md.
API_EVENTOS = "/api/eventos"
API_EVENTOS_APP = "/api/app/eventos"
ADMIN_EVENTOS = "/admin/eventos"
_intentos_evento: dict[str, list] = {}       # freno por IP del login por padrón
_intentos_evento_op: dict[str, list] = {}    # ... y del de los operadores de puerta
_SIN_CACHE = {"Cache-Control": "no-store"}

# Qué sección del panel exige cada ruta (fail-closed, ver PERMISOS_RUTAS).
PERMISOS_RUTAS.update({
    ADMIN_EVENTOS + "/lista": "eventos",
    ADMIN_EVENTOS: "eventos",
    ADMIN_EVENTOS + "/{evento_id}": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/resumen": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/configuracion": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/estado": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/foto": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/reservas": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/reservas.csv": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/reserva/{reserva_id}/anular": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/reserva/{reserva_id}/nota": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/padron": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/padron/csv": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/padron/{padron_id}/activo": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/cortesia": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/operadores": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/operador": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/operador/{operador_id}/activo": "eventos",
    ADMIN_EVENTOS + "/{evento_id}/operador/{operador_id}/restablecer": "eventos",
    ADMIN_EVENTOS + "/puerta/lista": "eventos_puerta",
    ADMIN_EVENTOS + "/{evento_id}/puerta": "eventos_puerta",
    ADMIN_EVENTOS + "/{evento_id}/puerta/buscar": "eventos_puerta",
    ADMIN_EVENTOS + "/{evento_id}/puerta/qr": "eventos_puerta",
    ADMIN_EVENTOS + "/{evento_id}/puerta/documento": "eventos_puerta",
})


# ---------- Helpers: marca, módulo, cobro ----------
def _ev_web(ev) -> str:
    """Prefijo de las páginas de un evento: la herramienta vieja o el módulo."""
    return "/fiesta" if ev.sindicato_id is None else "/eventos"


def _ev_destino_reserva(ev, r) -> str:
    """A qué pantalla vuelve quien terminó de pagar o abre una reserva pendiente."""
    return f"/eventos/ver/{ev.id}" if r.cuil else f"/eventos/{ev.id}"


def _ev_modulo_activo(s, sid) -> bool:
    sind = s.get(Sindicato, sid, options=db._sin_bytes(Sindicato)) if sid else None
    return bool(sind and "eventos" in (sind.modulos_habilitados or []))


def _ev_logo_url(s, sid: int) -> str:
    n = s.exec(select(_sa_func.coalesce(_sa_func.octet_length(Sindicato.logo_datos), 0))
               .where(Sindicato.id == sid)).first() or 0
    return f"/logo/{sid}?v={n}" if n else ""


def _ev_marca(s, ev) -> dict:
    sind = s.get(Sindicato, ev.sindicato_id, options=db._sin_bytes(Sindicato)) if ev.sindicato_id else None
    return {"id": ev.sindicato_id, "nombre": sind.nombre if sind else "",
            "logo_url": _ev_logo_url(s, ev.sindicato_id) if sind else ""}


def _ev_cobro(s, ev) -> dict:
    """Con qué credenciales se cobra este evento: las del sindicato dueño,
    descifradas, y SIN caer a las variables de entorno si no las tiene (E4). Con
    MP_MOCK=1 el cobro se simula para todos (E12)."""
    c = db.eventos_mp_credenciales(s, ev.sindicato_id)
    token = c["token"] if c["secreto"] else ""
    descriptor = mercadopago.limpiar_descriptor(ev.descriptor_cobro, fiesta.DESCRIPTOR_LARGO)
    if not descriptor:
        sind = s.get(Sindicato, ev.sindicato_id, options=db._sin_bytes(Sindicato))
        descriptor = fiesta.descriptor_por_defecto(sind.nombre if sind else "")
    rutas = {"notificacion": f"{API_EVENTOS}/mp/webhook/{ev.sindicato_id}",
             "vuelta": "/eventos/pago/vuelta", "simulado": "/eventos/mp-simulado"}
    return {"token": token, "modo": mercadopago.modo(token),
            "kw": {"token": token, "descriptor": descriptor, "rutas": rutas}}


def _ev_contexto_pagina(s, ev, extra: dict) -> dict:
    """Variables que reciben las páginas del módulo además de las de siempre:
    `modulo`, `marca` (sindicato y logo), `web` y `api` (prefijos de las rutas)."""
    base = {"modulo": True, "marca": _ev_marca(s, ev), "web": "/eventos",
            "api": f"{API_EVENTOS}/{ev.id}"}
    base.update(extra)
    return base


# ---------- Helpers: reserva, cobro y pago (públicos del módulo) ----------
def _ev_url_pago(r) -> str:
    if r.estado != "pendiente":
        return ""
    if mercadopago.modo("") == "mock":
        return f"/eventos/mp-simulado/{r.id}"
    if r.mp_init_point:
        return r.mp_init_point
    return (f"https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id={r.mp_preference_id}"
            if r.mp_preference_id else "")


def _ev_reserva_publica(r, ev) -> dict:
    d = db.fiesta_reserva_dict(r, ev)
    d["vence_en"] = fiesta.segundos_restantes(r.vence) if r.estado == "pendiente" else 0
    d["url_entrada"] = f"/eventos/entrada/{r.id}" if r.estado == "pagada" else ""
    d["url_pago"] = _ev_url_pago(r)
    d["init_point"] = d["url_pago"]
    for k in ("emitida_por", "sobrecupo", "nota"):
        d.pop(k, None)
    return d


def _ev_estado(s, ev, padron=None, cuil: str = None, nombre: str = "") -> dict:
    """Lo que ve el afiliado de un evento: lugares, sus reservas y el modo de
    cobro. Con `padron` (legajo + DNI) o con `cuil` (la app)."""
    db.fiesta_vencer_pendientes(s, ev.id)
    generales = db.fiesta_disponibles(s, ev)
    mias = min(db.fiesta_disponibles(s, ev, padron.id if padron else None,
                                     None if padron else cuil), generales)
    filas = (db.fiesta_reservas_del_padron(s, ev.id, padron.id) if padron
             else db.fiesta_reservas_del_cuil(s, ev.id, cuil))
    return {"evento": db.fiesta_evento_dict(s, ev),
            "afiliado": {"nombre": padron.nombre if padron else nombre,
                         "legajo": padron.legajo if padron else ""},
            "disponibles_generales": generales, "disponibles_mias": mias,
            "reservas": [_ev_reserva_publica(r, ev) for r in filas],
            "mp_modo": _ev_cobro(s, ev)["modo"]}


def _ev_reservar(request: Request, s, ev, crear) -> dict:
    """Crea la reserva (`crear()` descuenta el cupo con el evento bloqueado) y,
    si tiene precio, el checkout de MercadoPago con las credenciales del
    sindicato; si MercadoPago no responde, la reserva se anula. Con precio 0 (E5)
    nace pagada y no pasa por el cobro."""
    cobro = _ev_cobro(s, ev)
    if ev.precio > 0 and cobro["modo"] == "apagado":
        raise ErrorApp("E-FIESTA-05")
    r = crear()
    if r.estado == "pagada":
        return {"reserva_id": r.id, "gratuita": True, "init_point": "",
                "url_entrada": f"/eventos/entrada/{r.id}"}
    reserva_id, titulo = r.id, f"{ev.nombre} ×{r.cantidad}"
    importe, vence = r.importe, fiesta.vence_iso_con_zona(r.vence)
    s.close()              # la conexión vuelve al pool antes de hablar con MercadoPago
    pref = mercadopago.crear_preferencia(reserva_id, titulo, importe, _base_url(request), vence,
                                         **cobro["kw"])
    with db.get_session() as s2:
        r = s2.get(db.FiestaReserva, reserva_id)
        if not pref:
            db.fiesta_anular_reserva(s2, r)
            raise ErrorApp("E-FIESTA-04")
        r.mp_preference_id = pref["id"]
        r.mp_init_point = pref["init_point"]
        s2.add(r)
        s2.commit()
    return {"reserva_id": reserva_id, "init_point": pref["init_point"]}


def _ev_anular_propia(s, r) -> dict:
    if r.estado != "pendiente":
        raise HTTPException(409, "Solo se puede anular una reserva pendiente de pago.")
    db.fiesta_anular_reserva(s, r)
    return {"ok": True}


def _ev_procesar_pago(s, pago: dict, sindicato_id=None) -> dict:
    """UN solo camino para el webhook y para el checkout simulado. Una reserva
    de un evento de OTRO sindicato (o de la herramienta vieja cuando llega por el
    aviso de un sindicato, y al revés) se trata como inexistente: un aviso no
    puede marcar pagada una reserva ajena."""
    try:
        reserva_id = int(pago.get("external_reference") or 0)
    except ValueError:
        reserva_id = 0
    r = s.get(db.FiestaReserva, reserva_id) if reserva_id else None
    ev = s.get(db.FiestaEvento, r.evento_id) if r else None
    if not r or not ev or ev.sindicato_id != sindicato_id:
        return {"resultado": "reserva inexistente", "estado": None}
    return db.fiesta_aplicar_pago(s, ev, reserva_id, pago)


def _ev_mock_pagar(s, ev, r, resultado) -> dict:
    """El resultado que 'eligió' la persona en la página simulada, por el MISMO
    camino que el webhook. Solo con MP_MOCK=1."""
    status = _MOCK_RESULTADOS.get(str(resultado))
    if not status:
        raise HTTPException(400, "Elegí aprobar, rechazar o dejar pendiente.")
    n = s.exec(select(db.FiestaAvisoPago).where(
        db.FiestaAvisoPago.mp_payment_id.like(f"MOCK-{r.id}-%"))).all()
    rid, importe, sid, destino = r.id, r.importe, ev.sindicato_id, _ev_destino_reserva(ev, r)
    pago = mercadopago.registrar_pago_mock(f"MOCK-{rid}-{len(n) + 1}", status, rid, importe)
    res = _ev_procesar_pago(s, pago, sid)
    return {"ok": True, "estado": res.get("estado"), "resultado": res.get("resultado"),
            "vuelta": f"{destino}#reserva-{rid}"}


async def _ev_webhook(request: Request, secreto: str, token: str, sindicato_id: int):
    """Aviso de MercadoPago. Firma inválida (o sin secreto) -> 401: falla
    cerrado. Otro tipo de aviso -> 200 y nada. El pago se confirma consultando a
    MercadoPago con el token de QUIEN cobra (nunca se le cree al cuerpo)."""
    q = request.query_params
    data_id = q.get("data.id") or q.get("id") or ""
    if not data_id:
        try:
            data_id = str(((await request.json()).get("data") or {}).get("id") or "")
        except Exception:
            data_id = ""
    firma_ok = mercadopago.validar_firma(request.headers.get("x-signature", ""),
                                         request.headers.get("x-request-id", ""),
                                         data_id, secreto)
    if not firma_ok:
        raise HTTPException(401, "Firma inválida.")
    if (q.get("type") or q.get("topic") or "") != "payment":
        return {"ok": True, "ignorado": True}

    def _trabajo():
        pago = mercadopago.obtener_pago(data_id, token)
        if pago is None:
            return None
        with db.get_session() as s:
            return _ev_procesar_pago(s, pago, sindicato_id)
    res = await run_in_threadpool(_trabajo)
    if res is None:
        # No se pudo confirmar con MercadoPago: un 503 hace que reintente.
        return JSONResponse({"ok": False, "detail": "No se pudo consultar el pago."}, status_code=503)
    return {"ok": True, "resultado": res.get("resultado")}


# ---------- Helpers: quién es quién ----------
def _ev_publico(s, evento_id: int, acceso: str = None):
    """El evento del módulo para una ruta pública: existe, es de un sindicato con
    el módulo, no es borrador y (si se pide) tiene ese acceso. Todo lo demás es
    404, sin decir cuál de las razones."""
    ev = s.exec(select(db.FiestaEvento).options(*db._sin_bytes(db.FiestaEvento))
                .where(db.FiestaEvento.id == evento_id)).first()
    if (not ev or ev.sindicato_id is None or ev.estado == "borrador"
            or not _ev_modulo_activo(s, ev.sindicato_id)
            or (acceso and ev.acceso != acceso)):
        raise HTTPException(404, "No existe ese evento.")
    return ev


def _ev_padron_de_sesion(request: Request, s, ev):
    """La persona del padrón del evento con sesión vigente, o None."""
    ses = sesion_actual(request, "fiesta")
    if not ses:
        return None
    try:
        padron_id = int(ses.get("ident") or 0)
    except ValueError:
        return None
    p = s.get(db.FiestaPadron, padron_id) if padron_id else None
    return p if p and p.evento_id == ev.id and p.activo else None


def _ev_exigir_padron(request: Request, s, ev):
    p = _ev_padron_de_sesion(request, s, ev)
    if not p:
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar con tu legajo y DNI.")
    return p


def _ev_app_ctx(request: Request) -> dict:
    """La sesión del afiliado para las rutas de la app: CUIL firmado, sindicato
    activo, módulo prendido y su seccional. Abre sesiones propias de la base:
    se llama ANTES de abrir la del pedido."""
    cuil = _cuil_seguro(request)
    if not sesion_actual(request, "trabajador") or not cuil:
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    sid = _sindicato_activo_trabajador(request, cuil)
    if not sid:
        raise HTTPException(403, "Elegí tu sindicato.")
    _exigir_modulo(sid, "eventos")
    activo, seccional_id = db.empadronamiento_activo(cuil, sid)
    if not activo:
        raise HTTPException(403, "Tu afiliación en este sindicato no está activa.")
    return {"cuil": cuil, "sid": sid, "seccional_id": seccional_id}


def _ev_app_evento(s, ctx: dict, evento_id: int, con_finalizados: bool = False):
    ev = db.evento_para_afiliado(s, ctx["sid"], ctx["seccional_id"], evento_id, con_finalizados)
    if not ev:
        raise HTTPException(404, "No existe ese evento.")
    return ev


def _ev_app_persona(s, ctx: dict) -> tuple:
    """(nombre de la cuenta, id del empadronamiento) del afiliado de la sesión."""
    cuenta = s.exec(select(db.CuentaTrabajador).where(db.CuentaTrabajador.cuil == ctx["cuil"])).first()
    t = s.exec(select(db.Trabajador).where(db.Trabajador.sindicato_id == ctx["sid"],
                                           db.Trabajador.cuil == ctx["cuil"])).first()
    return (cuenta.nombre if cuenta else ""), (t.id if t else None)


def _ev_reserva_propia(request: Request, s, reserva_id: int, token: str = ""):
    """(evento, reserva) si quien pide es dueño de esa reserva: el afiliado de la
    app (por el CUIL de su sesión), la persona del padrón del evento o quien trae
    el token de la reserva (las cortesías, que llegan por enlace). 404 si no."""
    r = s.get(db.FiestaReserva, reserva_id)
    ev = s.get(db.FiestaEvento, r.evento_id) if r else None
    if not r or not ev or ev.sindicato_id is None or not _ev_modulo_activo(s, ev.sindicato_id):
        raise HTTPException(404, "No existe esa entrada.")
    if token and secrets.compare_digest(token.encode("utf-8"), r.token.encode("utf-8")):
        return ev, r
    cuil = _cuil_seguro(request)
    if r.cuil and cuil and secrets.compare_digest(cuil.encode("utf-8"), r.cuil.encode("utf-8")):
        return ev, r
    if r.padron_id:
        p = _ev_padron_de_sesion(request, s, ev)
        if p and p.id == r.padron_id:
            return ev, r
    raise HTTPException(404, "No existe esa entrada.")


def _ev_exigir_mock() -> None:
    if mercadopago.modo("") != "mock":
        raise HTTPException(404, "No existe")


def _ev_sesion_panel(request: Request) -> tuple:
    """(sindicato_id, alcance) de quien pide, con el permiso de la ruta. Abre
    sesiones propias de la base: va ANTES de abrir la del pedido."""
    sid = exigir_sindicato(request)
    return sid, _alcance_de(request)


def _ev_del_panel(s, sid: int, evento_id: int, alcance, escritura: bool = False):
    """El evento de ESTE sindicato dentro del alcance de quien pide, o 404
    (ajeno, inexistente o de otra seccional). Con `escritura`, un evento general
    es de solo lectura para quien está acotado: 403 (E8). Exige el módulo."""
    if not _ev_modulo_activo(s, sid):
        raise HTTPException(403, "Este módulo no está habilitado para tu sindicato.")
    hallado = db.evento_de_sindicato(s, sid, evento_id, alcance)
    if not hallado:
        raise HTTPException(404, "No existe ese evento.")
    ev, propio = hallado
    if escritura and not propio:
        raise _sin_permiso("Este evento es de todo el sindicato: lo administra el administrador general.")
    return ev


def _ev_autorizar_panel(request: Request, evento_id: int, escritura: bool) -> None:
    """Para las rutas async que leen un archivo: se autoriza ANTES de leerlo."""
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        _ev_del_panel(s, sid, evento_id, alcance, escritura)


def _ev_nombre_panel(s, request: Request) -> str:
    u = s.get(db.UsuarioSindicato, _uid_sesion(request))
    return f"panel: {u.nombre}" if u and getattr(u, "nombre", "") else f"panel: {_uid_sesion(request)}"


# ---------- Helpers: administración del evento ----------
def _ev_reserva_sindicato(ev, r, base: str = "") -> dict:
    d = db.fiesta_reserva_dict(r)
    d["url_entrada"] = f"{base}/eventos/entrada/{r.id}?t={r.token}" if r.estado == "pagada" else ""
    d["cuil"] = r.cuil
    return d


def _ev_reserva_de(s, ev, reserva_id: int):
    r = s.get(db.FiestaReserva, reserva_id)
    if not r or r.evento_id != ev.id:
        raise HTTPException(404, "No existe esa reserva.")
    return r


def _ev_reservas_csv(s, ev, estado, tipo, q, ingreso):
    import csv as _csv
    import io as _io
    filas = db.fiesta_listar_reservas(s, ev.id, estado, tipo, q, ingreso)
    buf = _io.StringIO()
    w = _csv.writer(buf, delimiter=";")
    w.writerow(["Reserva", "Tipo", "Nombre", "Legajo", "DNI", "CUIL", "Cantidad", "Importe", "Estado",
                "Creada", "Pagada", "Ingresados", "Ultimo ingreso", "Sobrecupo", "Nota"])
    for r in filas:
        w.writerow([fiesta.numero_reserva(r.id), r.tipo, _csv_seguro(r.nombre), _csv_seguro(r.legajo),
                    r.dni, r.cuil, r.cantidad, r.importe, r.estado, r.creada, r.pagada_en, r.ingresados,
                    r.ultimo_ingreso, "si" if r.sobrecupo else "", _csv_seguro(r.nota)])
    return BinResponse(content=("﻿" + buf.getvalue()).encode("utf-8"),
                       media_type="text/csv; charset=utf-8",
                       headers={"Content-Disposition": f'attachment; filename="reservas-evento-{ev.id}.csv"'})


def _ev_anular_sindicato(s, ev, reserva_id: int) -> dict:
    """Anula una pendiente o una cortesía (devuelven el cupo). Una pagada por
    MercadoPago no se anula acá: se devuelve en MercadoPago."""
    r = _ev_reserva_de(s, ev, reserva_id)
    if not (r.estado == "pendiente" or (r.tipo == "cortesia" and r.estado == "pagada")):
        raise HTTPException(409, "Solo se anula una reserva pendiente o una cortesía. "
                                 "Un pago hecho se devuelve desde MercadoPago.")
    db.fiesta_anular_reserva(s, r)
    return {"ok": True}


def _ev_exigir_padron_propio(ev) -> None:
    if ev.acceso != "padron":
        raise HTTPException(409, "Este evento no usa un padrón propio: lo sacan los afiliados desde la app.")


def _ev_padron_listar(s, ev, q: str) -> dict:
    cond = [db.FiestaPadron.evento_id == ev.id]
    q = fiesta.sin_control(q, 100)
    if q:
        patron = f"%{q}%"
        cond.append(db.or_(db.FiestaPadron.nombre.ilike(patron), db.FiestaPadron.legajo.ilike(patron),
                           db.FiestaPadron.dni.like(f"%{fiesta.normalizar_dni(q) or q}%")))
    filas = s.exec(select(db.FiestaPadron).where(*cond).order_by(db.FiestaPadron.nombre)
                   .limit(300)).all()
    total = s.exec(select(_sa_func.count()).select_from(db.FiestaPadron)
                   .where(db.FiestaPadron.evento_id == ev.id)).one()
    return {"padron": [_fiesta_padron_dict(p) for p in filas], "total": total}


def _ev_padron_alta(s, ev, datos: dict) -> dict:
    legajo = fiesta.normalizar_legajo(datos.get("legajo"))
    dni, nombre = fiesta.normalizar_dni(datos.get("dni")), fiesta.sin_control(datos.get("nombre"), 200)
    mail = fiesta.sin_control(datos.get("mail"), 200)
    motivo = fiesta.validar_fila(legajo, dni, nombre, mail)
    if motivo:
        raise ErrorApp("E-FIESTA-11", motivo)
    r = db.fiesta_cargar_padron(s, ev.id, [{"legajo": legajo, "dni": dni, "nombre": nombre, "mail": mail}])
    return {"ok": True, **r}


def _ev_padron_csv(s, ev, parseo: dict, confirmar: str) -> dict:
    existentes = set(s.exec(select(db.FiestaPadron.legajo).where(
        db.FiestaPadron.evento_id == ev.id)).all())
    nuevos = sum(1 for f in parseo["filas"] if f["legajo"] not in existentes)
    salida = {"ensayo": confirmar != "1", "filas": len(parseo["filas"]), "nuevos": nuevos,
              "actualizados": len(parseo["filas"]) - nuevos, "errores": parseo["errores"],
              "muestra": parseo["filas"][:20]}
    if confirmar == "1":
        db.fiesta_cargar_padron(s, ev.id, parseo["filas"])
    return salida


def _ev_padron_activo(s, ev, padron_id: int, datos: dict) -> dict:
    p = s.get(db.FiestaPadron, padron_id)
    if not p or p.evento_id != ev.id:
        raise HTTPException(404, "No existe esa persona en el padrón.")
    p.activo = bool(datos.get("activo"))
    s.add(p)
    s.commit()
    return {"ok": True, "activo": p.activo}


def _ev_cortesia(request: Request, s, ev, datos: dict, quien: str) -> dict:
    """Entrada a nombre de una persona (D7): sin pago, descuenta del tope
    general. Si se da un mail y el canal está prendido, se le manda el enlace."""
    nombre = fiesta.sin_control(datos.get("nombre"), 200)
    dni = fiesta.normalizar_dni(datos.get("dni"))
    mail = fiesta.sin_control(datos.get("mail"), 200)
    if not nombre:
        raise HTTPException(400, "Falta el nombre.")
    if not fiesta.dni_valido(dni):
        raise HTTPException(400, "El DNI tiene que tener 7 u 8 dígitos.")
    cantidad = datos.get("cantidad")
    if cantidad is None or cantidad == "":
        cantidad = 1
    if not fiesta.cantidad_valida(cantidad):
        raise HTTPException(400, "La cantidad de entradas tiene que ser un número de 1 en adelante.")
    r = db.fiesta_crear_cortesia(s, ev, nombre, dni, cantidad,
                                 fiesta.sin_control(datos.get("leyenda"), 100), quien)
    url = f"{_base_url(request)}/eventos/entrada/{r.id}?t={r.token}"
    reserva_id, cantidad = r.id, r.cantidad
    titulo, cuando, lugar, horas = ev.nombre, fiesta.fecha_texto(ev.fecha_hora, con_anio=True), ev.lugar, ev.horas_antes
    s.close()              # el mail sale con la conexión ya devuelta al pool
    enviado = False
    if mail and correo.habilitado():
        enviado = correo.enviar(
            mail, f"Tu entrada: {titulo}",
            f"Hola {nombre}, esta es tu entrada para {titulo} ({cuando}"
            f", {lugar}), para {cantidad} persona(s).\n\n{url}\n\n"
            f"Se habilita {horas} horas antes del evento. Mostrá el código QR en la puerta.")
    return {"reserva_id": reserva_id, "url_entrada": url, "mail_enviado": enviado}


def _ev_config_leer(s, ev, propio: bool = True) -> dict:
    return {"evento": db.fiesta_evento_dict(s, ev), "mp_modo": _ev_cobro(s, ev)["modo"],
            "modelo_ticket": ticket_modelos.normalizar(ev.modelo_ticket),
            "ticket_con_foto": bool(ev.ticket_con_foto),
            "modelos_ticket": ticket_modelos.catalogo(), "puede_editar": propio}


def _ev_seccional_id(valor):
    """El id de seccional que vino en el cuerpo: None si no se eligió ninguna
    (vacío, null o 0) y 422 si no es un id posible (texto, lista, decimal,
    negativo o más grande que un entero de 32 bits)."""
    if valor is None or valor == "" or (isinstance(valor, int) and not isinstance(valor, bool) and valor == 0):
        return None
    if isinstance(valor, str) and valor.strip().isascii() and valor.strip().isdigit():
        valor = int(valor.strip())
    if not isinstance(valor, int) or isinstance(valor, bool) or not 0 < valor <= _ID_MAX:
        raise HTTPException(422, "La seccional no es válida.")
    return valor


def _ev_validar_config(s, datos: dict, ev, puede_seccional: bool) -> dict:
    """Valida TODO y devuelve lo que se va a escribir; no toca nada. El módulo
    admite precio 0 (evento gratuito, E5)."""
    nombre, lugar = fiesta.sin_control(datos.get("nombre"), 200), fiesta.sin_control(datos.get("lugar"), 200)
    if not nombre:
        raise HTTPException(400, "Falta el nombre del evento.")
    fecha_hora = str(datos.get("fecha_hora", "")).strip().replace(" ", "T")
    if not fiesta.parsear(fecha_hora):
        raise HTTPException(400, "La fecha y hora no se entienden (AAAA-MM-DDTHH:MM).")
    for clave, que in (("precio", "El precio"), ("tope_por_afiliado", "El tope por afiliado"),
                       ("tope_general", "El tope general")):
        crudo = datos.get(clave)
        if isinstance(crudo, float) and not crudo.is_integer():
            raise HTTPException(400, f"{que}: poné un número entero, sin decimales.")
    v = {
        "nombre": nombre, "lugar": lugar, "fecha_hora": fecha_hora,
        "direccion": fiesta.sin_control(datos.get("direccion"), 200),
        "leyenda_ticket": fiesta.sin_control(datos.get("leyenda_ticket"), 500),
        "leyenda_cortesia": (fiesta.sin_control(datos.get("leyenda_cortesia"), 100)
                             or fiesta.LEYENDA_CORTESIA),
        "precio": _fiesta_entero(datos, "precio", 0, 100_000_000, "El precio"),
        "tope_por_afiliado": _fiesta_entero(datos, "tope_por_afiliado", 1, 100, "El tope por afiliado"),
        "tope_general": _fiesta_entero(datos, "tope_general", 1, 100_000, "El tope general"),
        "horas_antes": _fiesta_entero(datos, "horas_antes", 0, 720, "Las horas antes"),
        "minutos_vencimiento": _fiesta_entero(datos, "minutos_vencimiento", 1, 1440, "El vencimiento"),
    }
    _fiesta_exigir_importe_que_entra(v["precio"], v["tope_por_afiliado"])
    if v["tope_por_afiliado"] > v["tope_general"]:
        raise HTTPException(400, "El tope por afiliado no puede ser mayor que el tope general de entradas.")
    if "modelo_ticket" in datos:
        if not ticket_modelos.es_valido(datos.get("modelo_ticket")):
            raise HTTPException(422, "Ese modelo de ticket no existe.")
        v["modelo_ticket"] = datos["modelo_ticket"]
    if "ticket_con_foto" in datos:
        if not isinstance(datos.get("ticket_con_foto"), bool):
            raise HTTPException(422, "«Ticket con foto» es sí o no.")
        v["ticket_con_foto"] = datos["ticket_con_foto"]
    if "descriptor_cobro" in datos:
        v["descriptor_cobro"] = mercadopago.limpiar_descriptor(
            str(datos.get("descriptor_cobro") or ""), fiesta.DESCRIPTOR_LARGO)
    if "filigrana_texto" in datos:
        v["filigrana_texto"] = fiesta.sin_control(datos.get("filigrana_texto"), 24)
        v["filigrana_texto"] = " ".join(v["filigrana_texto"].split())
    if "descripcion" in datos:
        v["descripcion"] = fiesta.limpiar(datos.get("descripcion"), 1000, varias_lineas=True)
    if "acceso" in datos:
        acceso = str(datos.get("acceso"))
        if acceso not in fiesta.ACCESOS:
            raise HTTPException(422, "El acceso es «app» o «padron».")
        if (ev is not None and ev.id and acceso != ev.acceso and s.exec(select(db.FiestaReserva.id).where(
                db.FiestaReserva.evento_id == ev.id, db.FiestaReserva.tipo == "afiliado")).first()):
            raise HTTPException(409, "El evento ya tiene reservas: no se puede cambiar quién saca entradas.")
        v["acceso"] = acceso
    if puede_seccional and "seccional_id" in datos:
        sec = _ev_seccional_id(datos.get("seccional_id"))
        if sec is None:
            v["seccional_id"] = None
        else:
            fila = s.get(db.Seccional, sec)
            sid_ev = ev.sindicato_id if ev is not None else None
            if not fila or (sid_ev is not None and fila.sindicato_id != sid_ev):
                raise HTTPException(422, "La seccional no es de este sindicato.")
            v["seccional_id"] = sec
    return v


def _ev_config_guardar(s, ev, datos: dict, puede_seccional: bool = False) -> dict:
    for k, val in _ev_validar_config(s, datos, ev, puede_seccional).items():
        setattr(ev, k, val)
    s.add(ev)
    s.commit()
    return {"ok": True, "evento": db.fiesta_evento_dict(s, ev)}


_TRANSICIONES_EVENTO = {("borrador", "publicado"), ("publicado", "finalizado"), ("publicado", "borrador")}


def _ev_cambiar_estado(s, ev, nuevo: str) -> dict:
    """Publicar, finalizar o volver a borrador. Publicar exige datos completos y,
    si cobra, credenciales de MercadoPago (o el mock); volver a borrador, que
    nadie haya reservado todavía; finalizar es definitivo y conserva todo."""
    if (ev.estado, nuevo) not in _TRANSICIONES_EVENTO:
        raise ErrorApp("E-EVENTO-03")
    if nuevo == "publicado":
        if not ev.nombre.strip() or not fiesta.parsear(ev.fecha_hora):
            raise HTTPException(409, "Para publicar el evento hace falta el nombre y la fecha.")
        if fiesta.evento_pasado(ev.fecha_hora):
            raise HTTPException(400, "La fecha del evento ya pasó: corregila antes de publicarlo.")
        if ev.precio > 0 and _ev_cobro(s, ev)["modo"] == "apagado":
            raise HTTPException(409, "Para cobrar entradas, plataforma tiene que cargar las credenciales "
                                     "de MercadoPago del sindicato. Un evento gratuito se publica igual.")
    if nuevo == "borrador" and s.exec(select(db.FiestaReserva.id).where(
            db.FiestaReserva.evento_id == ev.id,
            db.FiestaReserva.estado.in_(("pendiente", "pagada")))).first():
        raise HTTPException(409, "El evento ya tiene reservas: no puede volver a borrador.")
    ev.estado = nuevo
    s.add(ev)
    s.commit()
    return {"ok": True, "estado": ev.estado}


def _ev_foto(s, ev, achicada, quitar: str) -> dict:
    if quitar == "1":
        ev.foto_datos, ev.foto_mime = None, ""
    elif achicada:
        ev.foto_datos, ev.foto_mime = achicada["datos"], achicada["mime"]
    else:
        raise HTTPException(400, "Elegí una imagen.")
    s.add(ev)
    s.commit()
    return {"ok": True, "foto": db.fiesta_tiene_foto(s, ev.id)}


def _ev_operadores(s, ev) -> dict:
    filas = s.exec(select(db.FiestaOperador).where(db.FiestaOperador.evento_id == ev.id)
                   .order_by(db.FiestaOperador.usuario)).all()
    return {"operadores": [_fiesta_operador_dict(o) for o in filas]}


def _ev_operador_alta(s, ev, datos: dict) -> dict:
    """En el módulo los operadores son solo de puerta (E14)."""
    usuario, clave = str(datos.get("usuario", "")).strip().lower(), str(datos.get("clave_inicial", ""))
    if not _RE_USUARIO_FIESTA.match(usuario):
        raise HTTPException(400, "El usuario: 3 a 30 letras minúsculas, números, punto, guion o guion bajo.")
    if len(clave) < CLAVE_INICIAL_MINIMA_FIESTA:
        raise HTTPException(400, f"La clave inicial tiene que tener al menos {CLAVE_INICIAL_MINIMA_FIESTA} caracteres.")
    if db.fiesta_operador_por_usuario(s, ev.id, usuario):
        raise HTTPException(409, "Ese usuario ya existe.")
    o = db.FiestaOperador(evento_id=ev.id, usuario=usuario, rol="puerta",
                          nombre=fiesta.sin_control(datos.get("nombre"), 100) or usuario,
                          clave_hash=auth.hashear_clave(clave), debe_cambiar_clave=True)
    s.add(o)
    s.commit()
    return {"ok": True, "operador": _fiesta_operador_dict(o)}


def _ev_operador_de(s, ev, operador_id: int):
    o = s.get(db.FiestaOperador, operador_id)
    if not o or o.evento_id != ev.id:
        raise HTTPException(404, "No existe ese usuario.")
    return o


def _ev_operador_activo(s, ev, operador_id: int, datos: dict) -> dict:
    o = _ev_operador_de(s, ev, operador_id)
    o.activo = bool(datos.get("activo"))
    s.add(o)
    s.commit()
    return {"ok": True, "activo": o.activo}


def _ev_operador_restablecer(s, ev, operador_id: int) -> JSONResponse:
    """Clave transitoria al azar, que se muestra UNA vez y obliga a elegir otra."""
    o = _ev_operador_de(s, ev, operador_id)
    clave = secrets.token_urlsafe(8)
    o.clave_hash, o.debe_cambiar_clave = auth.hashear_clave(clave), True
    s.add(o)
    s.commit()
    return JSONResponse({"ok": True, "clave": clave}, headers=_SIN_CACHE)


def _ev_clave_propia(s, op, datos: dict) -> dict:
    actual, nueva, repetir = (str(datos.get(k, "")).strip() for k in ("actual", "nueva", "repetir"))
    if not auth.verificar_clave(actual, op.clave_hash):
        raise HTTPException(400, "La clave actual no es correcta.")
    if len(nueva) < CLAVE_MINIMA_FIESTA:
        raise HTTPException(400, f"La clave nueva tiene que tener al menos {CLAVE_MINIMA_FIESTA} caracteres.")
    if nueva != repetir:
        raise HTTPException(400, "Las dos claves nuevas no coinciden.")
    if nueva == actual:
        raise HTTPException(400, "La clave nueva tiene que ser distinta de la actual.")
    op.clave_hash, op.debe_cambiar_clave = auth.hashear_clave(nueva), False
    s.add(op)
    s.commit()
    return {"ok": True}


# ---------- Helpers: la puerta ----------
def _ev_ingreso_qr(s, ev, quien: str, datos: dict) -> dict:
    """Lo que leyó el escáner. `token` y `k` (o `texto`, la URL entera del QR).
    Sin `cantidad` registra a todos los que faltan; con `solo_verificar` no
    registra nada."""
    token, k = str(datos.get("token", "")).strip(), str(datos.get("k", "")).strip()
    if not token and datos.get("texto"):
        token, k = fiesta.leer_qr(str(datos["texto"]))
    r = s.exec(select(db.FiestaReserva).where(
        db.FiestaReserva.token == token, db.FiestaReserva.evento_id == ev.id)).first() if token else None
    if not r:
        raise HTTPException(404, "Esa entrada no existe.")
    if not verificar_codigo_efimero(token, k):
        raise ErrorApp("E-FIESTA-07")
    if r.estado != "pagada":
        raise ErrorApp({"anulada": "E-EVENTO-04", "vencida": "E-EVENTO-05"}.get(r.estado, "E-FIESTA-09"))
    if datos.get("solo_verificar"):
        return {"ok": True, "registrado": False, "reserva": db.fiesta_reserva_dict(r),
                "ya_ingresados": r.ingresados, "faltan": r.cantidad - r.ingresados}
    res = db.fiesta_registrar_ingreso(s, r.id, datos.get("cantidad"), "qr", quien)
    return {"ok": True, "registrado": True, **res}


def _ev_ingreso_documento(s, ev, quien: str, datos: dict) -> dict:
    motivo = fiesta.sin_control(datos.get("motivo"), 300)
    if not motivo:
        raise HTTPException(400, "Escribí el motivo del ingreso (por ejemplo: perdió el teléfono).")
    try:
        reserva_id = int(datos.get("reserva_id"))
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(400, "Falta la reserva.")
    _id_valido(reserva_id, "No existe esa reserva.")
    r = _ev_reserva_de(s, ev, reserva_id)
    res = db.fiesta_registrar_ingreso(s, r.id, datos.get("cantidad"), "documento", quien, motivo[:300])
    return {"ok": True, **res}


def _ev_buscar(s, ev, q: str) -> JSONResponse:
    filas = db.fiesta_buscar_para_puerta(s, ev.id, q)
    return JSONResponse({"reservas": [db.fiesta_reserva_dict(r) for r in filas]}, headers=_SIN_CACHE)


def _ev_puerta_evento(s, evento_id: int):
    """El evento de una ruta de puerta: publicado o finalizado (la puerta puede
    seguir abierta un rato), con el módulo prendido."""
    return _ev_publico(s, evento_id)


def _ev_operador_de_sesion(request: Request, s, ev, pendiente_ok: bool = False):
    return _fiesta_operador(request, s, ev, pendiente_ok=pendiente_ok)


# ---------- El ticket y la verificación del QR ----------
def _ev_entrada_render(request: Request, s, ev, r, t: str = ""):
    """El ticket (o la redirección si todavía no está pagado)."""
    db.fiesta_vencer_pendientes(s, ev.id)
    s.refresh(r)
    if r.estado == "pendiente":
        return RedirectResponse(f"{_ev_destino_reserva(ev, r)}#reserva-{r.id}", status_code=303)
    if r.estado != "pagada":
        raise HTTPException(404, "Esta entrada ya no está disponible.")
    evento = db.fiesta_evento_dict(s, ev)
    reserva = db.fiesta_reserva_dict(r, ev)
    habilitada, desde = fiesta.ventana_entrada(ev.fecha_hora, ev.horas_antes)
    marca = _ev_marca(s, ev)
    filigrana_texto = ev.filigrana_texto or fiesta.filigrana_por_defecto(marca["nombre"])
    hay_foto = db.fiesta_tiene_foto(s, ev.id)
    sello_foto = ""
    if hay_foto:
        sello_foto = str(s.exec(select(_sa_func.octet_length(db.FiestaEvento.foto_datos))
                                .where(db.FiestaEvento.id == ev.id)).first() or "")
    modelo = ticket_modelos.normalizar(ev.modelo_ticket)
    con_foto = ticket_modelos.usa_foto(modelo, bool(ev.ticket_con_foto), hay_foto)
    es_cortesia = r.tipo == "cortesia"
    horas_antes, token, rid, evid, destino = ev.horas_antes, r.token, r.id, ev.id, _ev_destino_reserva(ev, r)
    qr_texto, vence_en = "", 0
    if habilitada:
        codigo, vence_en = codigo_efimero(token)
        qr_texto = fiesta.contenido_qr(_base_url(request), token, codigo, "/eventos")
    renovar = f"{API_EVENTOS}/entrada/{rid}/qr" + (f"?t={t}" if t else "")
    return templates.TemplateResponse("fiesta_entrada.html", {
        "request": request, "evento": evento, "reserva": reserva, "habilitada": habilitada,
        "entrada_desde": fiesta.fecha_texto(desde, con_anio=True),
        "horas_antes": horas_antes, "horas_texto": fiesta.horas_texto(horas_antes),
        "qr_svg": qr_svg(qr_texto) if qr_texto else "", "qr_vence_en": vence_en,
        "filigrana": filigrana_svg(filigrana_texto, "#9a7d3e", "#efdfb4"),
        "url_renovar": renovar, "url_verificar": qr_texto,
        "modulo": True, "marca": marca, "sindicato_nombre": marca["nombre"],
        "ticket": {
            "modelo": modelo, "con_foto": con_foto,
            "foto_url": f"/eventos/foto/{evid}?v={sello_foto}" if hay_foto else "",
            "logo_url": marca["logo_url"], "logo_alt": marca["nombre"],
            "volver_url": "" if es_cortesia else destino,
            "filigrana_texto": filigrana_texto, "renovar_url": renovar}})


# =====================================================================
# Panel del sindicato: /admin/eventos*  (sección eventos / eventos_puerta)
# =====================================================================
@app.get(ADMIN_EVENTOS + "/lista")
def api_admin_eventos_lista(request: Request):
    """Los eventos del sindicato (alcance en la consulta; los generales se ven
    en solo lectura si se está acotado, con `propio` en false)."""
    return _ev_lista_respuesta(request)


@app.get(ADMIN_EVENTOS + "/puerta/lista")
def api_admin_eventos_puerta_lista(request: Request):
    """La misma lista, para quien solo tiene el permiso de la puerta (la ruta de
    arriba exige el de administrar): ve los eventos y entra a su puerta."""
    return _ev_lista_respuesta(request)


def _ev_lista_respuesta(request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        if not _ev_modulo_activo(s, sid):
            raise HTTPException(403, "Este módulo no está habilitado para tu sindicato.")
        secs = [{"id": x.id, "nombre": x.nombre} for x in s.exec(
            select(db.Seccional).where(db.Seccional.sindicato_id == sid).order_by(db.Seccional.nombre)).all()
            if alcance is None or x.id in alcance]
        return JSONResponse({"eventos": db.eventos_del_sindicato(s, sid, alcance),
                             "seccionales": secs, "puede_general": alcance is None,
                             "mp_modo": db.eventos_mp_modo(s, sid),
                             "modelos_ticket": ticket_modelos.catalogo()}, headers=_SIN_CACHE)


@app.post(ADMIN_EVENTOS)
def api_admin_eventos_alta(request: Request, datos: dict = Body(...)):
    """Alta de un evento: nace en borrador. Quien está acotado lo crea en su
    seccional (vacía = la suya); el administrador general, general o de una."""
    sid, alcance = _ev_sesion_panel(request)
    seccional = _seccional_en_alcance(request, _ev_seccional_id(datos.get("seccional_id")))
    datos = {"precio": 0, "tope_por_afiliado": 4, "tope_general": 1000, "horas_antes": 24,
             "minutos_vencimiento": 30, **datos, "seccional_id": seccional}
    with db.get_session() as s:
        if not _ev_modulo_activo(s, sid):
            raise HTTPException(403, "Este módulo no está habilitado para tu sindicato.")
        if seccional:
            fila = s.get(db.Seccional, seccional)
            if not fila or fila.sindicato_id != sid:
                raise HTTPException(422, "La seccional no es de este sindicato.")
        datos.setdefault("acceso", "app")
        ev = db.FiestaEvento(sindicato_id=sid, estado="borrador", creado_por=_ev_nombre_panel(s, request))
        valores = _ev_validar_config(s, datos, None, True)
        valores["seccional_id"] = seccional
        for k, v in valores.items():
            setattr(ev, k, v)
        s.add(ev)
        s.commit()
        s.refresh(ev)
        return {"ok": True, "evento": db.fiesta_evento_dict(s, ev)}


@app.get(ADMIN_EVENTOS + "/{evento_id}", response_class=HTMLResponse)
def admin_evento_pagina(evento_id: int, request: Request):
    """La página del evento (pantalla de gala, administración)."""
    sid, alcance = _ev_sesion_panel(request)
    puede_puerta = db.tiene_permiso(_uid_sesion(request), "eventos_puerta")
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        evento = db.fiesta_evento_dict(s, ev)
        nombre = _ev_nombre_panel(s, request)
        ctx = _ev_contexto_pagina(s, ev, {
            "web": ADMIN_EVENTOS, "api": f"{ADMIN_EVENTOS}/{ev.id}", "panel": True,
            "puede_puerta": puede_puerta, "mp_modo": _ev_cobro(s, ev)["modo"]})
    return templates.TemplateResponse("fiesta_sindicato.html", {
        "request": request, "evento": evento,
        "operador": {"usuario": "", "nombre": nombre, "rol": "admin", "debe_cambiar_clave": False},
        **ctx})


@app.get(ADMIN_EVENTOS + "/{evento_id}/puerta", response_class=HTMLResponse)
def admin_evento_puerta_pagina(evento_id: int, request: Request):
    """La puerta del evento para quien solo tiene el permiso de la puerta
    (`eventos_puerta`): el escáner y el ingreso con documento, sin la
    configuración. Las acciones van por /admin/eventos/{id}/puerta/*."""
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        evento = db.fiesta_evento_dict(s, ev)
        nombre = _ev_nombre_panel(s, request)
        ctx = _ev_contexto_pagina(s, ev, {
            "web": ADMIN_EVENTOS, "api": f"{ADMIN_EVENTOS}/{ev.id}", "panel": True, "puerta": True,
            "mp_modo": _ev_cobro(s, ev)["modo"]})
    return templates.TemplateResponse("fiesta_sindicato.html", {
        "request": request, "evento": evento,
        "operador": {"usuario": "", "nombre": nombre, "rol": "puerta", "debe_cambiar_clave": False},
        **ctx})


@app.get(ADMIN_EVENTOS + "/{evento_id}/resumen")
def api_admin_evento_resumen(evento_id: int, request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        propio = db.evento_de_sindicato(s, sid, evento_id, alcance)[1]
        return JSONResponse({"evento": db.fiesta_evento_dict(s, ev),
                             "contadores": db.fiesta_contadores(s, ev),
                             "mp_modo": _ev_cobro(s, ev)["modo"], "puede_editar": propio},
                            headers=_SIN_CACHE)


@app.get(ADMIN_EVENTOS + "/{evento_id}/configuracion")
def api_admin_evento_config(evento_id: int, request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        propio = db.evento_de_sindicato(s, sid, evento_id, alcance)[1]
        return JSONResponse(_ev_config_leer(s, ev, propio), headers=_SIN_CACHE)


@app.post(ADMIN_EVENTOS + "/{evento_id}/configuracion")
def api_admin_evento_config_guardar(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_config_guardar(s, ev, datos, puede_seccional=alcance is None)


@app.post(ADMIN_EVENTOS + "/{evento_id}/estado")
def api_admin_evento_estado(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_cambiar_estado(s, ev, str(datos.get("estado", "")))


@app.post(ADMIN_EVENTOS + "/{evento_id}/foto")
async def api_admin_evento_foto(evento_id: int, request: Request, archivo: UploadFile = File(None),
                                quitar: str = Form("")):
    """Foto de fondo del evento: se achica como cualquier imagen publicada."""
    await run_in_threadpool(_ev_autorizar_panel, request, evento_id, True)
    datos = await archivo.read(imagenes.TOPE_ENTRADA + 1) if archivo is not None and archivo.filename else b""
    achicada = _achicar_o_error(datos, "publicacion", archivo.filename) if datos and quitar != "1" else None

    def _trabajo():
        sid, alcance = _ev_sesion_panel(request)
        with db.get_session() as s:
            ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
            return _ev_foto(s, ev, achicada, quitar)
    return await run_in_threadpool(_trabajo)


@app.get(ADMIN_EVENTOS + "/{evento_id}/reservas")
def api_admin_evento_reservas(evento_id: int, request: Request, estado: str = "", tipo: str = "",
                              q: str = "", ingreso: str = "todas"):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        filas = db.fiesta_listar_reservas(s, ev.id, estado, tipo, q, ingreso)
        return JSONResponse({"reservas": [_ev_reserva_sindicato(ev, r) for r in filas[:1000]],
                             "total": len(filas)}, headers=_SIN_CACHE)


@app.get(ADMIN_EVENTOS + "/{evento_id}/reservas.csv")
def api_admin_evento_reservas_csv(evento_id: int, request: Request, estado: str = "", tipo: str = "",
                                  q: str = "", ingreso: str = "todas"):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        return _ev_reservas_csv(s, ev, estado, tipo, q, ingreso)


@app.post(ADMIN_EVENTOS + "/{evento_id}/reserva/{reserva_id}/anular")
def api_admin_evento_reserva_anular(evento_id: int, reserva_id: int, request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_anular_sindicato(s, ev, reserva_id)


@app.post(ADMIN_EVENTOS + "/{evento_id}/reserva/{reserva_id}/nota")
def api_admin_evento_reserva_nota(evento_id: int, reserva_id: int, request: Request,
                                  datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        r = _ev_reserva_de(s, ev, reserva_id)
        r.nota = fiesta.sin_control(datos.get("nota"), 500)
        s.add(r)
        s.commit()
        return {"ok": True}


@app.get(ADMIN_EVENTOS + "/{evento_id}/padron")
def api_admin_evento_padron(evento_id: int, request: Request, q: str = ""):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        _ev_exigir_padron_propio(ev)
        return JSONResponse(_ev_padron_listar(s, ev, q), headers=_SIN_CACHE)


@app.post(ADMIN_EVENTOS + "/{evento_id}/padron")
def api_admin_evento_padron_alta(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        _ev_exigir_padron_propio(ev)
        return _ev_padron_alta(s, ev, datos)


@app.post(ADMIN_EVENTOS + "/{evento_id}/padron/csv")
async def api_admin_evento_padron_csv(evento_id: int, request: Request, archivo: UploadFile = File(...),
                                      confirmar: str = Form("")):
    """Ensayo por defecto; con confirmar=1 escribe. Las filas buenas entran
    aunque otras fallen."""
    await run_in_threadpool(_ev_autorizar_panel, request, evento_id, True)
    datos = await archivo.read(FIESTA_TOPE_CSV_BYTES + 1)
    if len(datos) > FIESTA_TOPE_CSV_BYTES:
        raise HTTPException(413, "El archivo pesa más de 2 MB.")
    parseo = fiesta.parsear_padron(_fiesta_decodificar_csv(datos))

    def _trabajo():
        sid, alcance = _ev_sesion_panel(request)
        with db.get_session() as s:
            ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
            _ev_exigir_padron_propio(ev)
            return _ev_padron_csv(s, ev, parseo, confirmar)
    return await run_in_threadpool(_trabajo)


@app.post(ADMIN_EVENTOS + "/{evento_id}/padron/{padron_id}/activo")
def api_admin_evento_padron_activo(evento_id: int, padron_id: int, request: Request,
                                   datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_padron_activo(s, ev, padron_id, datos)


@app.post(ADMIN_EVENTOS + "/{evento_id}/cortesia")
def api_admin_evento_cortesia(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_cortesia(request, s, ev, datos, _ev_nombre_panel(s, request))


@app.get(ADMIN_EVENTOS + "/{evento_id}/operadores")
def api_admin_evento_operadores(evento_id: int, request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        return JSONResponse(_ev_operadores(s, ev), headers=_SIN_CACHE)


@app.post(ADMIN_EVENTOS + "/{evento_id}/operador")
def api_admin_evento_operador_alta(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_operador_alta(s, ev, datos)


@app.post(ADMIN_EVENTOS + "/{evento_id}/operador/{operador_id}/activo")
def api_admin_evento_operador_activo(evento_id: int, operador_id: int, request: Request,
                                     datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_operador_activo(s, ev, operador_id, datos)


@app.post(ADMIN_EVENTOS + "/{evento_id}/operador/{operador_id}/restablecer")
def api_admin_evento_operador_restablecer(evento_id: int, operador_id: int, request: Request):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance, escritura=True)
        return _ev_operador_restablecer(s, ev, operador_id)


@app.get(ADMIN_EVENTOS + "/{evento_id}/puerta/buscar")
def api_admin_evento_puerta_buscar(evento_id: int, request: Request, q: str = ""):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        return _ev_buscar(s, ev, q)


@app.post(ADMIN_EVENTOS + "/{evento_id}/puerta/qr")
def api_admin_evento_puerta_qr(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        return _ev_ingreso_qr(s, ev, _ev_nombre_panel(s, request), datos)


@app.post(ADMIN_EVENTOS + "/{evento_id}/puerta/documento")
def api_admin_evento_puerta_documento(evento_id: int, request: Request, datos: dict = Body(...)):
    sid, alcance = _ev_sesion_panel(request)
    with db.get_session() as s:
        ev = _ev_del_panel(s, sid, evento_id, alcance)
        return _ev_ingreso_documento(s, ev, _ev_nombre_panel(s, request), datos)


# =====================================================================
# Afiliado por la app: sesión de trabajador + módulo (acceso = app)
# =====================================================================
@app.get(API_EVENTOS_APP)
def api_app_eventos(request: Request):
    """Los eventos publicados de su sindicato y su seccional, con sus reservas."""
    ctx = _ev_app_ctx(request)
    with db.get_session() as s:
        nombre, _ = _ev_app_persona(s, ctx)
        eventos = [_ev_estado(s, e, cuil=ctx["cuil"], nombre=nombre)
                   for e in db.eventos_para_afiliado(s, ctx["sid"], ctx["seccional_id"])]
        return JSONResponse({"eventos": eventos}, headers=_SIN_CACHE)


@app.get(API_EVENTOS_APP + "/{evento_id}")
def api_app_evento(evento_id: int, request: Request):
    ctx = _ev_app_ctx(request)
    with db.get_session() as s:
        ev = _ev_app_evento(s, ctx, evento_id, con_finalizados=True)
        nombre, _ = _ev_app_persona(s, ctx)
        return JSONResponse(_ev_estado(s, ev, cuil=ctx["cuil"], nombre=nombre), headers=_SIN_CACHE)


@app.post(API_EVENTOS_APP + "/{evento_id}/reservar")
def api_app_evento_reservar(evento_id: int, request: Request, datos: dict = Body(...)):
    ctx = _ev_app_ctx(request)
    with db.get_session() as s:
        ev = _ev_app_evento(s, ctx, evento_id, con_finalizados=True)
        if ev.estado != "publicado":
            raise ErrorApp("E-EVENTO-01")
        nombre, trabajador_id = _ev_app_persona(s, ctx)
        return _ev_reservar(request, s, ev, lambda: db.fiesta_crear_reserva_app(
            s, ev, ctx["cuil"], nombre, trabajador_id, datos.get("cantidad")))


def _ev_app_reserva(s, ctx: dict, evento_id: int, reserva_id: int, con_finalizados: bool = False):
    ev = _ev_app_evento(s, ctx, evento_id, con_finalizados)
    db.fiesta_vencer_pendientes(s, ev.id)
    r = s.get(db.FiestaReserva, reserva_id)
    if not r or r.evento_id != ev.id or r.cuil != ctx["cuil"]:
        raise HTTPException(404, "No existe esa reserva.")
    return ev, r


@app.get(API_EVENTOS_APP + "/{evento_id}/reserva/{reserva_id}")
def api_app_evento_reserva(evento_id: int, reserva_id: int, request: Request):
    ctx = _ev_app_ctx(request)
    with db.get_session() as s:
        ev, r = _ev_app_reserva(s, ctx, evento_id, reserva_id, con_finalizados=True)
        return JSONResponse(_ev_reserva_publica(r, ev), headers=_SIN_CACHE)


@app.post(API_EVENTOS_APP + "/{evento_id}/reserva/{reserva_id}/anular")
def api_app_evento_reserva_anular(evento_id: int, reserva_id: int, request: Request):
    ctx = _ev_app_ctx(request)
    with db.get_session() as s:
        _, r = _ev_app_reserva(s, ctx, evento_id, reserva_id)
        return _ev_anular_propia(s, r)


@app.get("/eventos/ver/{evento_id}", response_class=HTMLResponse)
def eventos_ver_pagina(evento_id: int, request: Request):
    """La pantalla de reserva del afiliado por la app (sesión de trabajador)."""
    try:
        ctx = _ev_app_ctx(request)
    except HTTPException:
        return RedirectResponse("/ingresar", status_code=303)
    with db.get_session() as s:
        ev = _ev_app_evento(s, ctx, evento_id, con_finalizados=True)
        nombre, _ = _ev_app_persona(s, ctx)
        evento = db.fiesta_evento_dict(s, ev)
        modo = _ev_cobro(s, ev)["modo"]
        extra = _ev_contexto_pagina(s, ev, {"api": f"{API_EVENTOS_APP}/{ev.id}", "app": True})
    return templates.TemplateResponse("fiesta_afiliado.html", {
        "request": request, "hay_evento": True, "evento": evento,
        "sesion": {"nombre": nombre, "legajo": "", "padron_id": None}, "mp_modo": modo, **extra})


# =====================================================================
# Padrón propio del evento (pública, legajo + DNI)
# =====================================================================
@app.get("/eventos/{evento_id}", response_class=HTMLResponse)
def eventos_padron_pagina(evento_id: int, request: Request):
    with db.get_session() as s:
        ev = _ev_publico(s, evento_id, "padron")
        evento = db.fiesta_evento_dict(s, ev)
        p = _ev_padron_de_sesion(request, s, ev)
        sesion = {"nombre": p.nombre, "legajo": p.legajo, "padron_id": p.id} if p else None
        modo = _ev_cobro(s, ev)["modo"]
        extra = _ev_contexto_pagina(s, ev, {})
    return templates.TemplateResponse("fiesta_afiliado.html", {
        "request": request, "hay_evento": True, "evento": evento, "sesion": sesion,
        "mp_modo": modo, **extra})


@app.post(API_EVENTOS + "/{evento_id}/entrar")
def api_evento_entrar(evento_id: int, request: Request, datos: dict = Body(...)):
    """Legajo + DNI: los dos tienen que coincidir con el padrón del evento. El
    error no dice cuál de los dos está mal."""
    if _login_bloqueado(request, _intentos_evento):
        raise ErrorApp("E-REGISTRO-05")
    with db.get_session() as s:
        ev = _ev_publico(s, evento_id, "padron")
        p = db.fiesta_padron_por_credenciales(s, ev.id, str(datos.get("legajo", "")),
                                              str(datos.get("dni", "")))
        if not p:
            _login_fallo(request, _intentos_evento)
            raise ErrorApp("E-FIESTA-01")
        _login_ok(request, _intentos_evento)
        resp = JSONResponse({"ok": True, "nombre": p.nombre})
        set_cookie_segura(resp, COOKIE_FIESTA, auth.crear_sesion("fiesta", p.id, ev.id, ident=str(p.id)))
    return resp


@app.post(API_EVENTOS + "/{evento_id}/salir")
def api_evento_salir(evento_id: int):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_FIESTA)
    return resp


@app.get(API_EVENTOS + "/{evento_id}/estado")
def api_evento_estado(evento_id: int, request: Request):
    if not sesion_actual(request, "fiesta"):
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    with db.get_session() as s:
        ev = _ev_publico(s, evento_id, "padron")
        p = _ev_exigir_padron(request, s, ev)
        return JSONResponse(_ev_estado(s, ev, padron=p), headers=_SIN_CACHE)


@app.post(API_EVENTOS + "/{evento_id}/reservar")
def api_evento_reservar(evento_id: int, request: Request, datos: dict = Body(...)):
    if not sesion_actual(request, "fiesta"):
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    with db.get_session() as s:
        ev = _ev_publico(s, evento_id, "padron")
        p = _ev_exigir_padron(request, s, ev)
        return _ev_reservar(request, s, ev, lambda: db.fiesta_crear_reserva(
            s, ev, p, datos.get("cantidad")))


def _ev_padron_reserva(request: Request, s, evento_id: int, reserva_id: int):
    ev = _ev_publico(s, evento_id, "padron")
    p = _ev_exigir_padron(request, s, ev)
    db.fiesta_vencer_pendientes(s, ev.id)
    r = s.get(db.FiestaReserva, reserva_id)
    if not r or r.padron_id != p.id:
        raise HTTPException(404, "No existe esa reserva.")
    return ev, r


@app.get(API_EVENTOS + "/{evento_id}/reserva/{reserva_id}")
def api_evento_reserva(evento_id: int, reserva_id: int, request: Request):
    if not sesion_actual(request, "fiesta"):
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    with db.get_session() as s:
        ev, r = _ev_padron_reserva(request, s, evento_id, reserva_id)
        return JSONResponse(_ev_reserva_publica(r, ev), headers=_SIN_CACHE)


@app.post(API_EVENTOS + "/{evento_id}/reserva/{reserva_id}/anular")
def api_evento_reserva_anular(evento_id: int, reserva_id: int, request: Request):
    if not sesion_actual(request, "fiesta"):
        raise HTTPException(401, "Tu sesión venció. Volvé a entrar.")
    with db.get_session() as s:
        _, r = _ev_padron_reserva(request, s, evento_id, reserva_id)
        return _ev_anular_propia(s, r)


# =====================================================================
# Comunes: ticket, QR, foto, vuelta de MercadoPago, webhook y simulado
# =====================================================================
@app.get("/eventos/entrada/{reserva_id}", response_class=HTMLResponse)
def eventos_entrada_pagina(reserva_id: int, request: Request, t: str = ""):
    with db.get_session() as s:
        try:
            ev, r = _ev_reserva_propia(request, s, reserva_id, t)
        except HTTPException:
            if not t and not sesion_actual(request, "fiesta") and not sesion_actual(request, "trabajador"):
                return RedirectResponse("/ingresar", status_code=303)
            raise
        return _ev_entrada_render(request, s, ev, r, t)


@app.get(API_EVENTOS + "/entrada/{reserva_id}/qr")
def api_evento_entrada_qr(reserva_id: int, request: Request, t: str = ""):
    """Renovación del QR efímero (10 min): la pantalla lo pide antes de que venza."""
    with db.get_session() as s:
        ev, r = _ev_reserva_propia(request, s, reserva_id, t)
        if r.estado != "pagada":
            raise ErrorApp("E-FIESTA-09")
        if not fiesta.ventana_entrada(ev.fecha_hora, ev.horas_antes)[0]:
            raise ErrorApp("E-FIESTA-06")
        token = r.token
    codigo, vence_en = codigo_efimero(token)
    texto = fiesta.contenido_qr(_base_url(request), token, codigo, "/eventos")
    return JSONResponse({"svg": qr_svg(texto), "vence_en": vence_en, "url_verificar": texto},
                        headers=_SIN_CACHE)


@app.get("/eventos/e/{token}", response_class=HTMLResponse)
def eventos_verificar(token: str, request: Request, k: str = ""):
    """Lo que abre cualquier lector de QR. Sin código, o con uno vencido o
    falso, no muestra a quién pertenece la entrada."""
    motivo, reserva, evento, marca = "", None, None, None
    with db.get_session() as s:
        r = s.exec(select(db.FiestaReserva).where(db.FiestaReserva.token == token)).first()
        ev = s.get(db.FiestaEvento, r.evento_id) if r else None
        if ev is not None and (ev.sindicato_id is None or not _ev_modulo_activo(s, ev.sindicato_id)):
            r, ev = None, None
        evento = db.fiesta_evento_dict(s, ev) if ev else None
        marca = _ev_marca(s, ev) if ev else None
        if not k or not r or not verificar_codigo_efimero(token, k):
            motivo = "El código venció o no es válido: pedile a la persona que renueve su pantalla."
        elif r.estado != "pagada":
            motivo = "Esta entrada no está vigente."
        else:
            reserva = db.fiesta_reserva_dict(r)
    return templates.TemplateResponse("fiesta_verificar.html", {
        "request": request, "valido": reserva is not None, "motivo": motivo,
        "evento": evento, "reserva": reserva, "modulo": True, "marca": marca})


@app.get("/eventos/foto/{evento_id}")
def eventos_foto(evento_id: int, request: Request):
    """La foto del evento: pública si está publicado o finalizado; un borrador
    solo la ve el panel del sindicato dueño (la vista previa)."""
    with db.get_session() as s:
        ev = s.exec(select(db.FiestaEvento).options(*db._sin_bytes(db.FiestaEvento))
                    .where(db.FiestaEvento.id == evento_id)).first()
        if not ev or ev.sindicato_id is None or not _ev_modulo_activo(s, ev.sindicato_id):
            raise HTTPException(404, "Sin foto")
        if ev.estado == "borrador":
            ses = sesion_actual(request, "sindicato")
            if not ses or ses.get("sid") != ev.sindicato_id:
                raise HTTPException(404, "Sin foto")
        if not db.fiesta_tiene_foto(s, ev.id):
            raise HTTPException(404, "Sin foto")
        e = s.get(db.FiestaEvento, evento_id)
        return BinResponse(content=e.foto_datos, media_type=e.foto_mime or "image/webp",
                           headers={"Cache-Control": "private, max-age=60"})


@app.get("/eventos/pago/vuelta")
def eventos_pago_vuelta(reserva: int = 0, estado: str = ""):
    """back_url de MercadoPago: la pantalla del afiliado confirma por polling."""
    destino = "/"
    if reserva > 0:
        with db.get_session() as s:
            r = s.get(db.FiestaReserva, int(reserva))
            ev = s.get(db.FiestaEvento, r.evento_id) if r else None
            if r and ev and ev.sindicato_id is not None:
                destino = f"{_ev_destino_reserva(ev, r)}#reserva-{r.id}"
    return RedirectResponse(destino, status_code=303)


@app.post(API_EVENTOS + "/mp/webhook/{sindicato_id}")
async def api_eventos_mp_webhook(sindicato_id: int, request: Request):
    """Aviso de MercadoPago de UN sindicato: la firma se valida con el secreto
    de ESE sindicato (descifrado acá, nunca devuelto) y el pago se consulta con
    su token. Un aviso de otro sindicato no puede tocar estas reservas."""
    _id_valido(sindicato_id, "No existe ese sindicato.")
    def _credenciales():
        with db.get_session() as s:
            return db.eventos_mp_credenciales(s, sindicato_id)
    c = await run_in_threadpool(_credenciales)
    return await _ev_webhook(request, c["secreto"], c["token"], sindicato_id)


@app.get("/eventos/mp-simulado/{reserva_id}", response_class=HTMLResponse)
def eventos_mp_simulado_pagina(reserva_id: int, request: Request):
    _ev_exigir_mock()
    with db.get_session() as s:
        ev, r = _ev_reserva_propia(request, s, reserva_id)
        evento = db.fiesta_evento_dict(s, ev)
        reserva = {"id": r.id, "numero": fiesta.numero_reserva(r.id), "nombre": r.nombre,
                   "cantidad": r.cantidad, "importe": r.importe}
        extra = _ev_contexto_pagina(s, ev, {"api_simulado": f"{API_EVENTOS}/mp-simulado/{r.id}"})
    return templates.TemplateResponse("fiesta_mp_simulado.html", {
        "request": request, "evento": evento, "reserva": reserva,
        "importe_texto": formato_ar.pesos(reserva["importe"]), **extra})


@app.post(API_EVENTOS + "/mp-simulado/{reserva_id}")
def api_eventos_mp_simulado(reserva_id: int, request: Request, datos: dict = Body(...)):
    """El resultado que 'eligió' la persona en la página simulada, aplicado por
    el MISMO camino que el webhook. Solo con MP_MOCK=1."""
    _ev_exigir_mock()
    with db.get_session() as s:
        ev, r = _ev_reserva_propia(request, s, reserva_id)
        return _ev_mock_pagar(s, ev, r, datos.get("resultado", ""))


# =====================================================================
# Operadores de puerta del evento (usuario y clave propios)
# =====================================================================
@app.get("/eventos/{evento_id}/puerta", response_class=HTMLResponse)
def eventos_puerta_pagina(evento_id: int, request: Request):
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        evento = db.fiesta_evento_dict(s, ev)
        operador = None
        ses = sesion_actual(request, "fiesta_op")
        op = s.get(db.FiestaOperador, int(ses.get("uid") or 0)) if ses else None
        if op and op.activo and op.evento_id == ev.id:
            operador = {"usuario": op.usuario, "nombre": op.nombre, "rol": "puerta",
                        "debe_cambiar_clave": op.debe_cambiar_clave}
        modo = _ev_cobro(s, ev)["modo"]
        extra = _ev_contexto_pagina(s, ev, {"puerta": True})
    return templates.TemplateResponse("fiesta_sindicato.html", {
        "request": request, "evento": evento, "operador": operador, "mp_modo": modo, **extra})


@app.post(API_EVENTOS + "/{evento_id}/puerta/entrar")
def api_evento_puerta_entrar(evento_id: int, request: Request, datos: dict = Body(...)):
    if _login_bloqueado(request, _intentos_evento_op):
        raise ErrorApp("E-REGISTRO-05")
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        op = db.fiesta_operador_por_usuario(s, ev.id, str(datos.get("usuario", "")))
        # Con usuario inexistente se verifica igual contra un hash de relleno: el
        # tiempo de respuesta no revela si el usuario existe.
        hash_a_probar = op.clave_hash if op else _HASH_RELLENO_FIESTA
        clave_ok = auth.verificar_clave(str(datos.get("clave", "")).strip(), hash_a_probar)
        if not op or not op.activo or not clave_ok:
            _login_fallo(request, _intentos_evento_op)
            raise ErrorApp("E-FIESTA-10")
        _login_ok(request, _intentos_evento_op)
        resp = JSONResponse({"ok": True, "rol": op.rol, "nombre": op.nombre,
                             "debe_cambiar_clave": op.debe_cambiar_clave})
        set_cookie_segura(resp, COOKIE_FIESTA_OP,
                          auth.crear_sesion("fiesta_op", op.id, ev.id, ident=op.usuario))
    return resp


@app.post(API_EVENTOS + "/{evento_id}/puerta/salir")
def api_evento_puerta_salir(evento_id: int):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_FIESTA_OP)
    return resp


@app.post(API_EVENTOS + "/{evento_id}/puerta/clave")
def api_evento_puerta_clave(evento_id: int, request: Request, datos: dict = Body(...)):
    """Cambio de clave propio (también el primer ingreso con la transitoria)."""
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        op = _ev_operador_de_sesion(request, s, ev, pendiente_ok=True)
        return _ev_clave_propia(s, op, datos)


@app.post(API_EVENTOS + "/{evento_id}/puerta/qr")
def api_evento_puerta_qr(evento_id: int, request: Request, datos: dict = Body(...)):
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        op = _ev_operador_de_sesion(request, s, ev)
        return _ev_ingreso_qr(s, ev, op.usuario, datos)


@app.post(API_EVENTOS + "/{evento_id}/puerta/documento")
def api_evento_puerta_documento(evento_id: int, request: Request, datos: dict = Body(...)):
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        op = _ev_operador_de_sesion(request, s, ev)
        return _ev_ingreso_documento(s, ev, op.usuario, datos)


@app.get(API_EVENTOS + "/{evento_id}/puerta/buscar")
def api_evento_puerta_buscar(evento_id: int, request: Request, q: str = ""):
    _fiesta_cookie(request, "fiesta_op")
    with db.get_session() as s:
        ev = _ev_puerta_evento(s, evento_id)
        _ev_operador_de_sesion(request, s, ev)
        return _ev_buscar(s, ev, q)


# =====================================================================
# Plataforma: las credenciales de MercadoPago de cada sindicato (E4, E11)
# =====================================================================
def _exigir_plataforma_nominal(request: Request):
    """Usuario NOMINAL de plataforma: ni el pase de /entornos ni el genérico de
    transición alcanzan para tocar credenciales de cobro."""
    exigir_plataforma(request)
    u = _usuario_plataforma_de_sesion(request)
    if not u or not u.activo:
        raise HTTPException(403, "Hace falta un usuario de plataforma con nombre propio.")
    return u


@app.get("/plataforma/sindicato/{sindicato_id}/mercadopago")
def plataforma_sindicato_mp_estado(sindicato_id: int, request: Request):
    """Si hay credenciales cargadas, quién las cargó y cuándo. NUNCA el valor."""
    _exigir_plataforma_nominal(request)
    _id_valido(sindicato_id, "No existe ese sindicato.")
    with db.get_session() as s:
        if not s.get(Sindicato, sindicato_id, options=db._sin_bytes(Sindicato)):
            raise HTTPException(404, "No existe ese sindicato.")
        return JSONResponse(db.eventos_mp_estado(s, sindicato_id), headers=_SIN_CACHE)


@app.post("/plataforma/sindicato/{sindicato_id}/mercadopago")
def plataforma_sindicato_mp_guardar(sindicato_id: int, request: Request, datos: dict = Body(...)):
    """{access_token, webhook_secret} las guarda cifradas (un valor vacío no pisa
    el que ya estaba); {quitar: true} las borra. Queda en la bitácora de
    plataforma quién y cuándo, nunca el valor."""
    usuario = _exigir_plataforma_nominal(request)
    _id_valido(sindicato_id, "No existe ese sindicato.")
    ip = _ip_de(request)
    with db.get_session() as s:
        if not s.get(Sindicato, sindicato_id, options=db._sin_bytes(Sindicato)):
            raise HTTPException(404, "No existe ese sindicato.")
        if datos.get("quitar") is True:
            pendientes = db.eventos_pendientes_de_pago(s, sindicato_id)
            if pendientes and datos.get("forzar") is not True:
                hay = "Hay 1 reserva pendiente" if pendientes == 1 else f"Hay {pendientes} reservas pendientes"
                raise HTTPException(409, f"{hay} de pago en los eventos de este "
                                         "sindicato: sin las credenciales no se podría validar su pago. "
                                         "Lo más seguro es esperar a que se paguen o venzan.")
            db.eventos_quitar_mp(s, sindicato_id, usuario.usuario)
            accion = "mp_quitar"
        else:
            token = str(datos.get("access_token") or "").strip()
            secreto = str(datos.get("webhook_secret") or "").strip()
            if not token and not secreto:
                raise HTTPException(400, "Falta el access token o el secreto del webhook.")
            if len(token) > 500 or len(secreto) > 500:
                raise HTTPException(400, "Alguno de los valores es demasiado largo.")
            previo = db.eventos_mp_estado(s, sindicato_id)
            if (previo["token"] or previo["secreto"]) and not previo["legibles"] and not (token and secreto):
                # Lo guardado no se puede descifrar: cargar una sola quedaría mezclado con algo ilegible.
                raise HTTPException(400, "Las credenciales guardadas no se pueden leer: cargá las dos de nuevo.")
            try:
                db.eventos_guardar_mp(s, sindicato_id, token, secreto, usuario.usuario)
            except secretos.ErrorSecretos:
                raise ErrorApp("E-EVENTO-02")
            accion = "mp_guardar"
        estado = db.eventos_mp_estado(s, sindicato_id)
    db.registrar_log_plataforma(accion, usuario.usuario, objetivo=f"sindicato:{sindicato_id}", ip=ip)
    return JSONResponse({"ok": True, **estado}, headers=_SIN_CACHE)
