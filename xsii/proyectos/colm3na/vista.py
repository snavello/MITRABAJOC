"""La vista del tablero de XSII (bloque 1): arma el JSON que lee la pantalla
(`docs/xsii/API.md`) y decide qué se puede hacer con cada tarea.

NO es puro: lee la base. Recibe la sesión del request (regla del proyecto: una
sesión por request, ningún helper abre la suya) y no escribe nada salvo en
`decidir`, `deshacer`, `registrar_insumo` y `retirar_insumo`, que llaman a las
funciones `xsii_*` de db.py. `main.py` solo enruta.

Las reglas de «se puede o no» de cada decisión viven en UNA función
(`regla_de_decision`) que usan tanto `acciones` como el POST.
"""

from __future__ import annotations

from datetime import date

from sqlmodel import select

import db
import fechas
import implementacion
import modulos
from xsii.motor import consulta, estados
from xsii.motor.catalogo import MODOS

from . import hitos as hitos_mod
from . import tablero as tablero_mod
from .asistidas import ASISTIDAS, ErrorAsistida, huella
from .catalogo import GRUPOS, INSUMOS, TAREAS

POR_CODIGO = {t.codigo: t for t in TAREAS}

ROTULOS = {
    "estados": {"hecha": "Hecha", "lista": "Se puede hacer", "en_curso": "En curso",
                "esperando": "Esperando un dato", "bloqueada": "Bloqueada", "no_aplica": "No aplica"},
    "modos": {"asistida": "Asistida", "herramienta": "Con herramienta",
              "aplicacion": "Por la aplicación", "manual": "Manual", "automatica": "Automática"},
    "decisiones": dict(db.XSII_ROTULOS_DECISION),
}

# Lo que dice `como` según el modo: en el bloque 1 todavía no hay asistente.
COMO = {
    "asistida": "Se hace en la pantalla de siempre; acá reviso el resultado.",
    "herramienta": "Se hace con la herramienta indicada; acá reviso el resultado.",
    "aplicacion": "Se hace en la pantalla de siempre; acá reviso el resultado.",
    "manual": "La hace una persona fuera del sistema; acá queda registrada.",
    "automatica": "La hace el sistema sola; acá se revisa el resultado.",
}

_SECCIONES_ADMIN = {
    "trabajadores": "Trabajadores", "seccionales": "Seccionales", "administradores": "Áreas y Usuarios",
    "aprendizaje": "Aprendizaje", "formulas": "Reglas", "conceptos": "Conceptos",
    "empleadores": "Empleadores", "listas": "Listas", "apariencia": "Apariencia",
    "noticias": "Noticias", "beneficios": "Beneficios", "notificaciones": "Notificaciones",
    "convenio": "Convenio", "encuestas": "Encuestas", "tramites": "Trámites", "reportes": "Reportes",
}
_HERRAMIENTAS = {"convenio-escalas": "Convenio y escalas", "asistente-tramites": "Asistente de trámites",
                 "calculadora-bancaria": "Calculadora bancaria"}


class NoDisponible(Exception):
    """El proyecto no tiene un sindicato de Colm3na al que mirar."""


# ------------------------------------------------------------------ pequeñas

def _cuando_a_dias(cuando: str) -> int | None:
    try:
        return max(0, (fechas.hoy() - date.fromisoformat((cuando or "")[:10])).days)
    except ValueError:
        return None


def _pedido_texto(dias: int | None) -> str:
    """«pedido hoy», «pedido ayer» o «pedido hace N días»."""
    if dias is None:
        return "pedido"
    if dias == 0:
        return "pedido hoy"
    if dias == 1:
        return "pedido ayer"
    return f"pedido hace {dias} días"


DIAS_DEMORADO = 2


def _lista_y(nombres: list) -> str:
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def donde_de(url: str | None, pid: int) -> dict | None:
    """`{"url", "rotulo"}` de la pantalla de una tarea, o None si no tiene."""
    if not url:
        return None
    base, _, ancla = url.partition("#")
    if base == "/plataforma":
        rotulo = "Plataforma"
    elif base == "/admin":
        rotulo = "Panel del sindicato" + (f" · {_SECCIONES_ADMIN.get(ancla, ancla.capitalize())}" if ancla else "")
    elif base.startswith("/entornos/herramientas/"):
        nombre = base.rsplit("/", 1)[-1]
        rotulo = "Herramientas · " + _HERRAMIENTAS.get(nombre, nombre.replace("-", " ").capitalize())
    elif base == "/app":
        rotulo = "App del afiliado"
    elif base == "/implementacion":
        rotulo, url = "Mesa de implementación", f"/implementacion?p={pid}"
    else:
        rotulo = base
    return {"url": url, "rotulo": rotulo}


def _niveles() -> dict:
    nivel: dict = {}
    for t in TAREAS:           # el catálogo valida que no hay ciclos; se recorre con memo
        def n(c):
            if c not in nivel:
                dep = POR_CODIGO[c].necesita
                nivel[c] = 0 if not dep else 1 + max(n(d) for d in dep)
            return nivel[c]
        n(t.codigo)
    return nivel


NIVELES = _niveles()
NECESITADA_POR = {t.codigo: [x.codigo for x in TAREAS if t.codigo in x.necesita] for t in TAREAS}


# ------------------------------------------------------------------ contexto

class Contexto:
    """Todo lo que hace falta para armar la vista de UN proyecto: se carga una
    vez por request, con la sesión que ya tiene la ruta."""

    def __init__(self, s, pid: int):
        self.proyecto = db.impl_proyecto(s, pid)
        if self.proyecto is None:
            raise LookupError(pid)
        self.pid = self.proyecto.id
        self.sindicato = s.get(db.Sindicato, self.proyecto.sindicato_id) if self.proyecto.sindicato_id else None
        self.sindicato_nombre = self.sindicato.nombre if self.sindicato else None
        self.sindicato_id = self.proyecto.sindicato_id
        self.proyecto_nombre = self.proyecto.nombre
        self.tareas, self.tb = [], {}
        # Primero lo que lee la sesión, después los controles (un control que
        # falla hace rollback y expira lo que quedó cargado). Decisiones e
        # insumos se leen siempre: un insumo se puede pedir antes del alta.
        self.decisiones = db.xsii_decisiones_activas(s, self.pid)
        self.insumos = {k: _InsumoPlano(i) for k, i in db.xsii_insumos_activos(s, self.pid).items()}
        self.tarjetas = {i: _TarjetaPlana(t) for i, t in db.xsii_tarjetas(
            s, self.pid, [x.tarjeta_id for x in self.insumos.values()]).items()}
        # Bloque 5: los archivos que subió el sindicato a esas tarjetas y los hitos de la Mesa.
        self.archivos_sindicato = db.xsii_archivos_nuevos(s, self.pid, [x.tarjeta_id for x in self.insumos.values()])
        self.hitos_datos = hitos_mod.cargar(s, self.pid)
        self._hitos_json = None
        if self.sindicato is None:
            return
        recibidos = {k: True for k, i in self.insumos.items() if i.estado == "recibido"}
        self.tareas, self.tb = tablero_mod.armar(
            s, self.sindicato.id, decisiones=self.decisiones, insumos=recibidos)

    @property
    def disponible(self) -> bool:
        return self.sindicato is not None

    @property
    def motivo_no_disponible(self) -> str:
        if self.proyecto.sindicato_id is None:
            return "Este proyecto todavía no tiene un sindicato asociado en Colm3na: no hay nada que controlar."
        return "El sindicato de este proyecto ya no existe en Colm3na: no hay nada que controlar."


class _InsumoPlano:
    """El registro de un insumo como datos simples (no objeto de la sesión)."""
    def __init__(self, i):
        self.clave, self.estado, self.tarjeta_id, self.archivo_id = i.clave, i.estado, i.tarjeta_id, i.archivo_id
        self.nota, self.quien, self.cuando = i.nota, i.quien_nombre, i.cuando


class _TarjetaPlana:
    def __init__(self, t):
        self.id, self.codigo, self.titulo, self.estado = t.id, t.codigo, t.titulo, t.estado


# ------------------------------------------------------------------ reglas

def _tipos_activos(ctx: Contexto, codigo: str) -> list:
    return [d["tipo"] for d in ctx.decisiones.get(codigo, [])]


def conflicto_entre_decisiones(tipo: str, activos) -> str:
    """La frase del conflicto entre `tipo` y las decisiones ya activas, o vacío.
    Lo que depende solo de las decisiones (no del estado calculado): se revalida
    adentro del candado de la tarea al escribir."""
    rot = db.XSII_ROTULOS_DECISION.get(tipo, tipo)
    if tipo in activos:
        return f"Ya hay una decisión «{rot}» activa en esta tarea."
    if tipo == "no_aplica" and "completada_a_mano" in activos:
        return "La tarea está completada a mano: deshacé eso antes de declararla no aplicable."
    if tipo == "completada_a_mano" and "no_aplica" in activos:
        return "Esta tarea no aplica: no hace falta completarla."
    # «Marcada como pendiente» y «no aplica» no conviven: se quita una antes de poner la otra.
    if tipo == "no_aplica" and "reabierta" in activos:
        return "La tarea está marcada como pendiente: quitá esa marca antes de declararla no aplicable."
    if tipo == "reabierta" and "no_aplica" in activos:
        return "Esta tarea no aplica: no hay nada que marcar como pendiente."
    return ""


def regla_de_decision(ctx: Contexto, codigo: str, tipo: str) -> tuple[bool, str]:
    """¿Se puede registrar la decisión `tipo` en la tarea ahora? `(True, "")` o
    `(False, frase)`. La única fuente de la tabla de reglas del contrato: la usan
    `acciones` (qué botones) y el POST (409 con esta misma frase)."""
    t, e = POR_CODIGO[codigo], ctx.tb[codigo]
    activos = _tipos_activos(ctx, codigo)
    if (frase := conflicto_entre_decisiones(tipo, activos)):
        return False, frase
    if tipo == "confirmada":
        if not t.confirmacion:
            return False, "Esta tarea no lleva confirmación."
        if e.estado == "no_aplica":
            return False, "Esta tarea no aplica: no hay nada que confirmar."
        if not (e.control and e.control.pasa):
            return False, "Todavía no se puede confirmar: el control de la tarea no pasa."
        if e.insumos_faltantes:
            return False, "Primero marcá que llegó el dato o archivo del sindicato."
    elif tipo == "completada_a_mano":
        if e.estado == "no_aplica":
            return False, "Esta tarea no aplica: no hace falta completarla."
        if e.estado == "hecha" and not e.a_mano:
            return False, "El control ya da esta tarea por hecha."
    elif tipo == "no_aplica":
        if e.no_aplica_por == "condicion":
            return False, "La tarea ya no aplica: " + _por_que_no_aplica(t)
    elif tipo == "reabierta":
        if e.estado == "no_aplica":
            return False, "Esta tarea no aplica: para retomarla usá «Volver a aplicar»."
        if e.estado != "hecha":
            return False, "La tarea todavía no figura como hecha: no hace falta marcarla como pendiente."
    elif tipo == "pospuesta":
        if e.resuelta:
            return False, "La tarea ya está resuelta: no hace falta posponerla."
    else:
        return False, "El tipo de decisión no es válido."
    return True, ""


def _por_que_no_aplica(t) -> str:
    nombre = modulos.MODULOS.get(t.aplica_si, t.aplica_si)
    return f"el módulo «{nombre}» no está contratado."


def acciones_de(ctx: Contexto, codigo: str) -> dict:
    return {"confirmar": regla_de_decision(ctx, codigo, "confirmada")[0],
            "completar_a_mano": regla_de_decision(ctx, codigo, "completada_a_mano")[0],
            "no_aplica": regla_de_decision(ctx, codigo, "no_aplica")[0],
            "posponer": regla_de_decision(ctx, codigo, "pospuesta")[0],
            "marcar_pendiente": regla_de_decision(ctx, codigo, "reabierta")[0],
            "deshacer": [x for x in db.XSII_DECISIONES if x in _tipos_activos(ctx, codigo)]}


# ------------------------------------------------------------------ JSON

def _tarjeta_json(ctx: Contexto, tarjeta_id) -> dict | None:
    t = ctx.tarjetas.get(tarjeta_id) if tarjeta_id else None
    if not t:
        return None
    return {"id": t.id, "codigo": t.codigo, "titulo": t.titulo, "estado": t.estado,
            "url": f"/implementacion?p={ctx.pid}"}


def insumo_json(ctx: Contexto, clave: str, sin_registrar: bool = False) -> dict:
    meta = INSUMOS[clave]
    reg = ctx.insumos.get(clave)
    dias = _cuando_a_dias(reg.cuando) if reg and reg.estado == "pedido" else None
    nuevos = 0
    if reg and reg.estado == "pedido" and reg.tarjeta_id:
        nuevos = sum(1 for cuando in ctx.archivos_sindicato.get(reg.tarjeta_id, []) if cuando > reg.cuando)
    return {"clave": clave, "nombre": meta["nombre"], "descripcion": meta["descripcion"],
            "tipo": meta["tipo"], "formato": meta["formato"],
            "estado": reg.estado if reg else "falta",
            "sin_registrar": bool(sin_registrar and reg is None),
            "dias": dias, "nota": reg.nota if reg else "",
            "quien": reg.quien if reg else "", "cuando": reg.cuando if reg else "",
            "tarjeta": _tarjeta_json(ctx, reg.tarjeta_id) if reg else None,
            "archivos_nuevos": nuevos}


_TILDES_CIFRA = {"revision": "revisión", "ubicacion": "ubicación", "padron": "padrón", "tramite": "trámite",
                 "tramites": "trámites", "areas": "áreas", "sesion": "sesión", "codigo": "código"}

# Lo que lee la persona en cada cifra de un control. Cada clave de `controles.py`
# tiene su frase: una que no está acá cae al nombre armado a partir de la clave
# (test_xsii_textos_claros.py avisa si aparece una sin frase).
ETIQUETAS_CIFRA = {
    "super_admins_activos": "Administradores principales activos",
    "con_clave_propia": "Con clave propia",
    "pendientes_de_clave": "Sin elegir su clave todavía",
    "canal_de_mail": "Canal de mail (1 = prendido, 0 = apagado)",
    "contrato": "Contrato cargado (1 = sí, 0 = no)",
    "clausula": "Cláusula marcada (1 = sí, 0 = no)",
    "seccionales": "Seccionales",
    "con_alcance_total": "Sedes centrales (ven todo el sindicato)",
    "sin_ubicar": "Sin ubicar en el mapa",
    "aproximadas": "Con ubicación aproximada",
    "ubicadas": "Ubicadas en el mapa",
    "areas_activas": "Áreas activas",
    "sin_permisos": "Áreas sin permisos",
    "areas_exigidas": "Áreas que reciben trámites",
    "areas_sin_usuario": "Áreas sin ningún usuario",
    "usuarios_con_clave_transitoria": "Usuarios que todavía tienen la clave inicial",
    "conceptos_de_ley": "Conceptos de aportes de ley cargados",
    "reglas_de_ley": "Reglas de aportes de ley cargadas",
    "esperados": "Aportes de ley que tienen que estar",
    "conceptos_de_afiliacion": "Conceptos de cuota sindical",
    "con_regla": "Conceptos de cuota con su regla",
    "conceptos_solidarios": "Conceptos de aporte solidario",
    "conceptos": "Conceptos propios del sindicato",
    "pendientes_de_revision": "Conceptos pendientes de revisar",
    "reglas": "Reglas en total",
    "reglas_propias": "Reglas propias del sindicato",
    "con_error": "Reglas que no se pueden evaluar",
    "tolerancia_alta": "Reglas con tolerancia alta",
    "con_vigencias_superpuestas": "Reglas con fechas de vigencia superpuestas",
    "descuentos_sin_regla": "Descuentos sin regla de control",
    "topes_cargados": "Topes de base imponible cargados",
    "convenio_asignado": "Convenio asignado (1 = sí, 0 = no)",
    "grillas_publicadas": "Grillas salariales publicadas",
    "afiliados_activos": "Afiliados activos",
    "sin_seccional": "Afiliados sin seccional",
    "sin_domicilio": "Sin domicilio (provincia o localidad)",
    "sin_mail": "Sin mail",
    "pendientes_de_ubicar": "Domicilios pendientes de ubicar",
    "empleadores": "Empleadores cargados",
    "cuit_de_conceptos_sin_importar": "CUIT de los recibos que no están dados de alta como empleador",
    "cuit_de_conceptos_invalidos": "CUIT de los recibos con número inválido",
    "listas_cargadas": "Listas cargadas",
    "plantillas_pedidas": "Listas que piden los formularios",
    "plantillas_sin_cargar": "Listas pedidas que faltan cargar",
    "publicados": "Formularios publicados",
    "validos": "Formularios publicados y completos",
    "borradores": "Formularios en borrador",
    "tramites": "Trámites iniciados",
    "terminados": "Trámites terminados",
    "documentos_vigentes": "Documentos del convenio vigentes",
    "indexados": "Documentos listos para consultar",
}


def _nombre_de_cifra(clave: str) -> str:
    if clave in ETIQUETAS_CIFRA:
        return ETIQUETAS_CIFRA[clave]
    return " ".join(_TILDES_CIFRA.get(p, p) for p in clave.split("_")).capitalize()


def _cifras(c) -> list:
    return [{"clave": k, "nombre": _nombre_de_cifra(k), "valor": v}
            for k, v in (c.cifras or {}).items()]


def _detalle_control(c) -> list:
    """Los grupos del detalle del control, vueltos a sanear en el borde (tope de items y de largo)."""
    return [estados.grupo_detalle(g.get("titulo"), g.get("items"), g.get("total"))
            for g in (c.detalle or []) if isinstance(g, dict)]


def _detalle(ctx: Contexto, t, e) -> str:
    """Una frase del estado; si alguien la marcó como pendiente, eso va primero."""
    base = _detalle_base(ctx, t, e)
    if e.reabierta:
        d = next((x for x in ctx.decisiones.get(t.codigo, []) if x["tipo"] == "reabierta"), {})
        marca = f"Marcada como pendiente por {d.get('quien') or '?'}" + (f": {d['motivo']}" if d.get("motivo") else "")
        return marca + (f" · {base}" if base else "")
    return base


def _detalle_base(ctx: Contexto, t, e) -> str:
    if e.estado == "no_aplica":
        if e.no_aplica_por == "condicion":
            return f"Módulo {modulos.MODULOS.get(t.aplica_si, t.aplica_si)} no contratado"
        motivo = (e.decision or {}).get("motivo") or ""
        return "Declarada no aplica" + (f": {motivo}" if motivo else "")
    if e.estado == "hecha" and e.a_mano:
        d = e.decision or {}
        return f"Completada a mano por {d.get('quien') or '?'}" + (f": {d['motivo']}" if d.get("motivo") else "")
    if e.estado == "bloqueada":
        return "Espera a " + _lista_y([POR_CODIGO[c].nombre for c in e.frenada_por])
    if e.estado == "esperando":
        partes = []
        for clave in e.insumos_faltantes:
            texto = INSUMOS[clave]["nombre"]
            reg = ctx.insumos.get(clave)
            if reg and reg.estado == "pedido":
                tj = ctx.tarjetas.get(reg.tarjeta_id)
                extra = _pedido_texto(_cuando_a_dias(reg.cuando))
                texto += f"; {extra}" + (f" ({tj.codigo})" if tj else "")
            partes.append(texto)
        return "Falta: " + " · ".join(partes)
    if e.falta_confirmar:
        return "Falta confirmar: " + (e.confirmacion or "")
    return e.control.resumen if e.control else ""


_ESTADO_CORTO = {"lista": "sin empezar", "en_curso": "en curso", "esperando": "esperando un dato",
                 "bloqueada": "bloqueada"}


def _aclaracion_previas(ctx: Contexto, t, e) -> str:
    """Si la tarea está hecha pero alguna tarea de la que depende todavía no, lo
    dice: el estado «hecha» sale de lo que el control ve HOY, y puede volver a
    quedar pendiente. Vacío si no hay nada que aclarar."""
    if e.estado != "hecha":
        return ""
    sin = [(POR_CODIGO[d].nombre, ctx.tb[d].estado) for d in t.necesita if not ctx.tb[d].resuelta]
    if not sin:
        return ""
    if len(sin) == 1:
        nombre, est = sin[0]
        resto = f"«{nombre}» sigue {_ESTADO_CORTO.get(est, est)}"
    else:
        resto = _lista_y([f"«{n}» ({_ESTADO_CORTO.get(est, est)})" for n, est in sin]) + " todavía no están resueltas"
    return f"Vale para lo cargado hasta ahora: {resto}, así que puede volver a quedar pendiente."


def tarea_json(ctx: Contexto, codigo: str) -> dict:
    t, e = POR_CODIGO[codigo], ctx.tb[codigo]
    c = e.control
    sin_registrar = e.estado != "no_aplica" and c is not None and estados.datos_cargados(t, c)
    return {
        "codigo": t.codigo, "nombre": t.nombre, "grupo": t.grupo, "modo": t.modo,
        "descripcion": t.descripcion, "para_que": t.para_que, "pasos": list(t.pasos),
        "aplica_si": t.aplica_si,
        "estado": e.estado, "con_observaciones": e.con_observaciones, "a_mano": e.a_mano,
        "pospuesta": e.pospuesta, "reabierta": e.reabierta, "no_aplica_por": e.no_aplica_por,
        "falta_confirmar": e.falta_confirmar, "confirmacion": t.confirmacion,
        "detalle": _detalle(ctx, t, e),
        "aclaracion": _aclaracion_previas(ctx, t, e),
        "asistida": codigo in ASISTIDAS,
        "necesita": list(t.necesita), "mejora_con": list(t.mejora_con),
        "frenada_por": [] if e.resuelta else list(e.frenada_por), "avisos": list(e.avisos),
        "camino": [] if e.resuelta else consulta.que_frena(ctx.tareas, ctx.tb, codigo),
        "necesitada_por": list(NECESITADA_POR[codigo]),
        "destraba": consulta.que_destraba(ctx.tareas, ctx.tb, codigo),
        "nivel": NIVELES[codigo],
        "donde": donde_de(t.donde, ctx.pid),
        "control": ({"estado": c.estado, "resumen": c.resumen, "cifras": _cifras(c),
                     "faltan": list(c.faltan), "en_curso": c.en_curso, "detalle": _detalle_control(c)}
                    if c else None),
        "decisiones": [dict(d) for d in ctx.decisiones.get(codigo, [])],
        "insumos": [insumo_json(ctx, k, sin_registrar) for k in t.insumos],
        "acciones": acciones_de(ctx, codigo),
        "hitos": hitos_mod.de_la_tarea(ctx, codigo),
    }


def _movimiento_json(m) -> dict:
    return {"id": m.id, "codigo": m.codigo, "tipo": m.tipo, "texto": m.texto,
            "cantidades": dict(m.cantidades or {}), "quien": m.quien_nombre, "cuando": m.cuando}


def _recomendada(ctx: Contexto) -> dict | None:
    codigo = consulta.recomendada(ctx.tareas, ctx.tb)
    if codigo is None:
        return None
    t, e = POR_CODIGO[codigo], ctx.tb[codigo]
    n = len(consulta.que_destraba(ctx.tareas, ctx.tb, codigo)["transitivo"])
    if e.falta_confirmar:
        por_que = "Solo falta que la confirmes."
    elif e.estado == "en_curso":
        por_que = "Ya está empezada: conviene terminarla."
    elif n >= 2:
        por_que = f"Es la que más destraba: {n} tareas dependen de esta."
    elif n == 1:
        por_que = "Destraba una tarea que depende de esta."
    else:
        por_que = "Se puede hacer ya y no frena a nadie."
    return {"codigo": codigo, "por_que": por_que, "destraba": n, "como": COMO[t.modo]}


def _demorados(ctx: Contexto) -> list:
    salida = []
    for clave, reg in ctx.insumos.items():
        if reg.estado != "pedido" or clave not in INSUMOS:
            continue
        tareas = [t for t in TAREAS if clave in t.insumos and not ctx.tb[t.codigo].resuelta]
        if not tareas:
            continue
        t = tareas[0]
        dias = _cuando_a_dias(reg.cuando)
        if dias is None or dias < DIAS_DEMORADO:
            continue
        frena = max(len(consulta.que_destraba(ctx.tareas, ctx.tb, x.codigo)["transitivo"]) for x in tareas) + 1
        salida.append({"clave": clave, "nombre": INSUMOS[clave]["nombre"], "codigo": t.codigo,
                       "dias": dias, "tarjeta": ({"codigo": tj["codigo"], "titulo": tj["titulo"]}
                                                       if (tj := _tarjeta_json(ctx, reg.tarjeta_id)) else None),
                       "frena": frena})
    salida.sort(key=lambda d: -d["dias"])
    return salida


def tablero_json(s, ctx: Contexto) -> dict:
    movs = [_movimiento_json(m) for m in db.xsii_movimientos(s, ctx.pid, limite=8)]
    salida = {
        "proyecto": {"id": ctx.pid, "nombre": ctx.proyecto_nombre, "sindicato_id": ctx.sindicato_id,
                     "sindicato_nombre": ctx.sindicato_nombre, "mesa_url": f"/implementacion?p={ctx.pid}"},
        "disponible": ctx.disponible, "motivo": "" if ctx.disponible else ctx.motivo_no_disponible,
        "grupos": list(GRUPOS), "rotulos": ROTULOS,
        "resumen": None, "recomendada": None, "alternativas": [], "demorados": [], "tareas": [],
        "movimientos": movs, "hitos": hitos_mod.resumen_tablero(ctx),
    }
    if ctx.disponible:
        salida.update({
            "resumen": consulta.resumen(ctx.tb), "recomendada": _recomendada(ctx),
            "alternativas": consulta.alternativas(ctx.tareas, ctx.tb), "demorados": _demorados(ctx),
            "tareas": [tarea_json(ctx, t.codigo) for t in TAREAS]})
    return salida


def ficha_json(s, ctx: Contexto, codigo: str) -> dict:
    t = POR_CODIGO[codigo]
    historial = db.xsii_movimientos(s, ctx.pid, codigo=codigo, claves_insumo=t.insumos, limite=50)
    return {"tarea": tarea_json(ctx, codigo), "historial": [_movimiento_json(m) for m in historial]}


def movimientos_json(s, ctx: Contexto, codigo: str = "", limite: int = 50) -> dict:
    t = POR_CODIGO.get(codigo)
    movs = db.xsii_movimientos(s, ctx.pid, codigo=codigo, claves_insumo=(t.insumos if t else ()), limite=limite)
    return {"movimientos": [_movimiento_json(m) for m in movs]}


def proyectos_json(s) -> dict:
    nombres = {i: n for i, n in s.exec(select(db.Sindicato.id, db.Sindicato.nombre)).all()}
    return {"proyectos": [{"id": p.id, "nombre": p.nombre, "activo": p.activo,
                           "sindicato_id": p.sindicato_id,
                           "sindicato_nombre": nombres.get(p.sindicato_id) if p.sindicato_id else None}
                          for p in db.impl_proyectos(s)]}


# ------------------------------------------------------------------ bloque 5: hitos de la Mesa

def hitos_json(ctx: Contexto) -> dict:
    return hitos_mod.hitos_json(ctx)


def enlazar_hito(s, ctx: Contexto, actor, hito_id: int, codigo: str) -> None:
    db.xsii_enlazar_hito(s, ctx.pid, actor, hito_id, codigo, POR_CODIGO[codigo].nombre)


def desenlazar_hito(s, ctx: Contexto, actor, hito_id: int, codigo: str) -> None:
    db.xsii_desenlazar_hito(s, ctx.pid, actor, hito_id, codigo, POR_CODIGO[codigo].nombre)


def aceptar_sugerencias(s, ctx: Contexto, actor, hitos) -> int:
    """Enlaza todas las sugeridas de esos hitos (todos si `hitos` es None), todo o nada.
    Un id que no es un hito de este proyecto es 404 y no se enlaza nada."""
    if hitos is not None:
        conocidos = {h["id"] for h in ctx.hitos_datos["hitos"]}
        if any(h not in conocidos for h in hitos):
            raise db.XsiiError(404, "Hay un hito que no existe en la Mesa de este proyecto.")
    return db.xsii_aceptar_hitos_sugeridos(s, ctx.pid, actor, hitos_mod.pares_a_aceptar(ctx, hitos))


def marcar_hito(s, ctx: Contexto, actor, hito_id: int) -> None:
    """Tilda el hito en la Mesa, revalidando ADENTRO de la transacción (con un tablero
    recién calculado) que siga propuesto. Levanta `XsiiError` (404, 409)."""
    if hitos_mod.hito_json(ctx, hito_id) is None:
        raise db.XsiiError(404, "No existe ese hito en la Mesa de este proyecto.")
    db.xsii_marcar_hito(s, ctx.pid, actor, hito_id,
                        lambda sesion: hitos_mod.revalidar(Contexto(sesion, ctx.pid), hito_id))


# ------------------------------------------------------------------ bloque 5: archivos de los insumos

def _insumo_con_tarjeta(ctx: Contexto, clave: str):
    reg = ctx.insumos.get(clave)
    return reg if reg is not None and reg.tarjeta_id else None


def archivos_de_insumo_json(s, ctx: Contexto, clave: str) -> dict:
    """`GET .../insumo/{clave}/archivos`: los archivos de la tarjeta enlazada, sin bytes."""
    reg = _insumo_con_tarjeta(ctx, clave)
    tarjeta = _tarjeta_json(ctx, reg.tarjeta_id) if reg else None
    if reg is None or tarjeta is None:
        return {"tarjeta": None, "archivos": []}
    return {"tarjeta": {"codigo": tarjeta["codigo"], "titulo": tarjeta["titulo"], "estado": tarjeta["estado"]},
            "archivos": [{"id": a.id, "codigo": a.codigo, "nombre": a.nombre, "tamano": a.tamano,
                          "subido_por": a.subido_por_nombre, "lado": a.subido_por_lado, "cuando": a.subido_en,
                          "datos_personales": a.datos_personales, "elegido": a.id == reg.archivo_id}
                         for a in db.xsii_archivos_de_tarjeta(s, ctx.pid, reg.tarjeta_id)]}


def fijar_archivo(s, ctx: Contexto, actor, clave: str, archivo_id: int) -> None:
    db.xsii_fijar_archivo(s, ctx.pid, actor, clave, INSUMOS[clave]["nombre"], archivo_id)


# ------------------------------------------------------------------ escrituras

def _exigir_disponible(ctx: Contexto) -> None:
    if not ctx.disponible:
        raise db.XsiiError(409, ctx.motivo_no_disponible)


def decidir(s, ctx: Contexto, actor, codigo: str, tipo: str, motivo) -> None:
    """Registra la decisión si las reglas lo permiten. Levanta `XsiiError`
    (400 dato inválido, 409 la regla no se cumple)."""
    if tipo not in db.XSII_DECISIONES:
        raise db.XsiiError(400, "El tipo de decisión no es válido.")
    _exigir_disponible(ctx)
    db.xsii_motivo(motivo, tipo in db.XSII_MOTIVO_OBLIGATORIO)
    puede, frase = regla_de_decision(ctx, codigo, tipo)
    if not puede:
        raise db.XsiiError(409, frase)
    t, e = POR_CODIGO[codigo], ctx.tb[codigo]

    def revalidar(activos):
        if (frase := conflicto_entre_decisiones(tipo, activos)):
            return frase
        # Si «hecha» dependía de una decisión (confirmación o completada a mano) y otra persona
        # la deshizo mientras tanto, ya no hay nada hecho que marcar como pendiente.
        if tipo == "reabierta" and (t.confirmacion or e.a_mano) \
                and not ({"confirmada", "completada_a_mano"} & set(activos)):
            return "La tarea dejó de figurar como hecha: no hace falta marcarla como pendiente."
        return ""
    db.xsii_decidir(s, ctx.pid, actor, codigo, t.nombre, tipo, motivo, revalidar=revalidar)


def reverificar(s, ctx: Contexto, actor, codigo: str, antes_cliente=None) -> dict:
    """`POST .../reverificar`: el tablero de `ctx` YA se calculó ahora (los controles
    corren en cada lectura), así que acá solo se deja constancia y se arma el
    resultado. No cambia decisiones. Levanta `XsiiError` (409 sin sindicato)."""
    _exigir_disponible(ctx)
    t, e = POR_CODIGO[codigo], ctx.tb[codigo]
    c = e.control
    pasa = bool(c and c.pasa)
    reg = db.xsii_reverificar(s, ctx.pid, actor, codigo, t.nombre, pasa, e.estado,
                              "" if pasa or c is None else (c.resumen or ""))
    antes = antes_cliente if antes_cliente in ROTULOS["estados"] else reg["antes"]
    return {"cuando": fechas.ahora_con_segundos(), "quien": db._impl_actor(actor).nombre, "pasa": pasa,
            "control": c.estado if c else None, "resumen": (c.resumen if c else "") or "",
            "estado": e.estado, "antes": antes, "cambio": antes is not None and antes != e.estado,
            "registrado": reg["registrado"]}


def deshacer(s, ctx: Contexto, actor, codigo: str, tipo: str, motivo) -> None:
    if tipo not in db.XSII_DECISIONES:
        raise db.XsiiError(400, "El tipo de decisión no es válido.")
    _exigir_disponible(ctx)
    db.xsii_deshacer(s, ctx.pid, actor, codigo, POR_CODIGO[codigo].nombre, tipo, motivo)


def registrar_insumo(s, ctx: Contexto, actor, clave: str, estado: str, tarjeta, nota) -> None:
    """`tarjeta`: código o id de una tarjeta de la Mesa de ESTE proyecto, o vacío.
    No exige sindicato: un insumo se puede pedir antes del alta."""
    tarjeta_id = None
    if tarjeta not in (None, ""):
        t = db.impl_tarjeta_por_codigo_o_id(s, ctx.pid, tarjeta)
        if t is None:
            raise db.XsiiError(400, "No encontré esa tarjeta en la Mesa de este proyecto.")
        tarjeta_id = t.id
    db.xsii_registrar_insumo(s, ctx.pid, actor, clave, INSUMOS[clave]["nombre"], estado, tarjeta_id, nota)


def retirar_insumo(s, ctx: Contexto, actor, clave: str) -> None:
    db.xsii_retirar_insumo(s, ctx.pid, actor, clave, INSUMOS[clave]["nombre"])


# ------------------------------------------------------------------ tareas asistidas (bloque 3)

def _modulo_asistido(codigo: str):
    """El módulo registrado para la tarea, o 404 (`XsiiError`) si no es asistida."""
    modulo = ASISTIDAS.get(codigo)
    if modulo is None:
        raise db.XsiiError(404, "Esta tarea no tiene carga desde planilla.")
    return modulo


def entrada_de(codigo: str) -> str:
    """Qué recibe la asistida de la tarea: `planilla` (Seccionales, Padrón) o
    `recibos` (Conceptos). Una tarea que no es asistida cuenta como planilla: las
    rutas de planilla le contestan el 404 de siempre."""
    modulo = ASISTIDAS.get(codigo)
    return getattr(modulo, "ENTRADA", "planilla") if modulo is not None else "planilla"


def asistida_json(ctx: Contexto, codigo: str, s=None) -> dict:
    """`GET .../asistida`: si hay carga desde planilla para la tarea y cómo es.
    Con `s` (la sesión del request) suma lo que sale de la base, si el módulo lo pide."""
    if codigo not in POR_CODIGO:
        raise db.XsiiError(404, "No existe la tarea.")
    modulo = ASISTIDAS.get(codigo)
    if modulo is None:
        return {"disponible": False, "motivo": "Esta tarea no tiene carga desde planilla."}
    salida = {"disponible": True, "motivo": ""}
    if not ctx.disponible:
        salida.update(disponible=False, motivo=ctx.motivo_no_disponible)
    elif ctx.tb[codigo].estado == "no_aplica":
        salida.update(disponible=False, motivo="Esta tarea no aplica a este sindicato: no hay nada que cargar.")
    salida.update(modulo.describir())
    if s is not None and ctx.disponible and hasattr(modulo, "contexto"):
        salida.update(modulo.contexto(s, ctx.sindicato_id))
    salida["archivo_mesa"] = _archivo_mesa(s, ctx, modulo) if s is not None and ctx.disponible else None
    return salida


def _exigir_asistida_disponible(ctx: Contexto, codigo: str):
    modulo = _modulo_asistido(codigo)
    if not ctx.disponible:
        raise db.XsiiError(409, ctx.motivo_no_disponible)
    if ctx.tb[codigo].estado == "no_aplica":
        raise db.XsiiError(409, "Esta tarea no aplica a este sindicato: no hay nada que cargar.")
    return modulo


def _archivo_mesa(s, ctx: Contexto, modulo) -> dict | None:
    """El archivo de la Mesa fijado al insumo de una asistida de planilla, o None."""
    if getattr(modulo, "ENTRADA", "planilla") != "planilla":
        return None
    reg = ctx.insumos.get(modulo.describir().get("insumo"))
    if reg is None or not reg.archivo_id:
        return None
    a = db.impl_archivo(s, ctx.pid, reg.archivo_id)
    if a is None or a.borrado_en:
        return None
    return {"id": a.id, "codigo": a.codigo, "nombre": a.nombre}


EXTENSIONES_NO_PLANILLA = frozenset(
    "pdf xls xlsx xlsm ods doc docx odt rtf zip rar 7z gz png jpg jpeg gif bmp webp heic tif tiff".split())


def leer_archivo_de_mesa(s, ctx: Contexto, actor, codigo: str, archivo_id: int) -> bytes:
    """Los bytes del archivo de la Mesa fijado al insumo de la asistida de planilla,
    registrando la descarga a nombre de la persona (motivo XSII). Hace commit de la
    descarga: queda dicha aunque lo que sigue falle. 404 si no es el archivo fijado
    a ESE insumo de ESTE proyecto; 409 si ya no está; 403 si no puede bajarlo."""
    modulo = _exigir_asistida_disponible(ctx, codigo)
    if getattr(modulo, "ENTRADA", "planilla") != "planilla":
        raise db.XsiiError(404, "Esta tarea no lee planillas.")
    reg = ctx.insumos.get(modulo.describir().get("insumo"))
    if reg is None or not reg.archivo_id or reg.archivo_id != archivo_id:
        raise db.XsiiError(404, "Ese archivo no es el que está fijado a este pedido.")
    meta = db.impl_archivo(s, ctx.pid, archivo_id)
    if meta is not None and not meta.borrado_en and (
            meta.nombre.lower().rsplit(".", 1)[-1] in EXTENSIONES_NO_PLANILLA if "." in meta.nombre else False):
        raise db.XsiiError(400, "El archivo de la Mesa no es una planilla (CSV): subí la planilla en CSV.")
    try:
        baja = db.impl_bajar_archivo(s, ctx.pid, archivo_id, actor, motivo="xsii")
    except implementacion.ErrorImpl as e:
        raise db.XsiiError(409 if e.codigo == "borrado" else 403, e.mensaje)
    if baja is None:
        raise db.XsiiError(404, "Ese archivo no es el que está fijado a este pedido.")
    return baja[1]


def asistida_ensayar(s, ctx: Contexto, codigo: str, contenido: bytes, opciones) -> dict:
    """El ensayo: no escribe nada (ni movimiento). Las tareas que esta necesita y
    no están resueltas NO lo frenan."""
    modulo = _exigir_asistida_disponible(ctx, codigo)
    try:
        return modulo.ensayar(s, ctx.sindicato_id, contenido, opciones)
    except ErrorAsistida as e:
        raise db.XsiiError(e.estado, e.mensaje)


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def asistida_cargar(s, ctx: Contexto, actor, codigo: str, contenido: bytes, opciones, huella_ensayo: str,
                    dejar_afuera) -> dict:
    """La carga, todo o nada. Adentro del candado de la tarea: reescribe lo que
    el ensayo mostró, deja el movimiento `asistida_carga`, el insumo `recibido` y
    devuelve lo que se escribió. La ruta hace el commit y vuelve a calcular el
    tablero para el control. Levanta `XsiiError` (400, 409)."""
    modulo = _exigir_asistida_disponible(ctx, codigo)
    estado = ctx.tb[codigo]
    if estado.estado == "bloqueada":
        nombres = _lista_y([POR_CODIGO[c].nombre for c in estado.frenada_por])
        raise db.XsiiError(409, f"Primero tiene que estar resuelta: {nombres}.")
    try:
        opciones = modulo.normalizar_opciones(opciones)
        if not huella_ensayo or huella_ensayo != huella(contenido, opciones):
            raise db.XsiiError(409, "El archivo cambió desde el ensayo: volvé a ensayar antes de cargar.")
        db.xsii_candado_de_tarea(s, ctx.pid, codigo)
        # Dos proyectos pueden apuntar al mismo sindicato: el candado por tarea
        # no los serializa entre sí y las dos cargas duplicarían las seccionales.
        db.xsii_candado_de_sindicato(s, ctx.sindicato_id, codigo)
        carga = modulo.cargar(s, ctx.sindicato_id, contenido, opciones, dejar_afuera)
    except ErrorAsistida as e:
        s.rollback()
        raise db.XsiiError(e.estado, e.mensaje)
    if not carga["creadas"] and not carga["actualizadas"]:
        s.rollback()
        raise db.XsiiError(409, "No hay nada para cargar: todo está rechazado, afuera o ya existe sin cambios.")
    t = POR_CODIGO[codigo]
    texto, cantidades = modulo.movimiento(carga)
    clave = modulo.describir()["insumo"]
    db.xsii_registrar_carga_asistida(s, ctx.pid, actor, codigo, t.nombre, clave, INSUMOS[clave]["nombre"],
                                     texto, cantidades)
    return carga


def asistida_resultado(ctx_antes: Contexto, ctx_despues: Contexto, codigo: str, carga: dict) -> dict:
    """La respuesta de la carga, armada con el tablero ya recalculado."""
    tarea = tarea_json(ctx_despues, codigo)
    antes = {c: e.estado for c, e in ctx_antes.tb.items()}
    destrabo = [{"codigo": c, "nombre": POR_CODIGO[c].nombre} for c, e in ctx_despues.tb.items()
                if antes.get(c) == "bloqueada" and e.estado != "bloqueada"]
    return {"carga": carga, "control": tarea["control"], "tarea": tarea, "destrabo": destrabo,
            "tablero_resumen": consulta.resumen(ctx_despues.tb)}


# ------------------------------------------------------------------ asistida con recibos (bloque 4b)

def asistida_recibos_preparar(ctx: Contexto, codigo: str):
    """Lo que hace falta ANTES de leer un recibo de muestra: la tarea tiene que ser
    de entrada `recibos`, disponible y con IA (o simulada). Devuelve `(modulo,
    sindicato_id)`. No lee la base: el ensayo no retiene ninguna sesión mientras la
    IA contesta. Levanta `XsiiError` (404, 409)."""
    modulo = _exigir_asistida_disponible(ctx, codigo)
    if getattr(modulo, "ENTRADA", "planilla") != "recibos":
        raise db.XsiiError(404, "Esta tarea no lee recibos.")
    ia = modulo.describir()["ia"]
    if not ia["disponible"]:
        raise db.XsiiError(409, ia["motivo"])
    return modulo, ctx.sindicato_id


def asistida_recibos_cargar(s, ctx: Contexto, actor, codigo: str, datos) -> dict:
    """La carga de los conceptos que la persona revisó, todo o nada y SIN commit
    (lo hace la ruta). Adentro de los candados de la tarea y del sindicato escribe
    con `conceptos_carga.aplicar` y deja el movimiento `asistida_carga` con solo
    números. No confirma la tarea ni marca ningún insumo. Levanta `XsiiError`
    (400 con `.detalle` por ítem, 409)."""
    modulo = _exigir_asistida_disponible(ctx, codigo)
    if getattr(modulo, "ENTRADA", "planilla") != "recibos":
        raise db.XsiiError(404, "Esta tarea no lee recibos.")
    estado = ctx.tb[codigo]
    if estado.estado == "bloqueada":
        nombres = _lista_y([POR_CODIGO[c].nombre for c in estado.frenada_por])
        raise db.XsiiError(409, f"Primero tiene que estar resuelta: {nombres}.")
    try:
        db.xsii_candado_de_tarea(s, ctx.pid, codigo)
        db.xsii_candado_de_sindicato(s, ctx.sindicato_id, codigo)
        carga = modulo.cargar(s, ctx.sindicato_id, datos)
    except ErrorAsistida as e:
        s.rollback()
        err = db.XsiiError(e.estado, e.mensaje)
        err.detalle = e.detalle
        raise err
    if not carga["cargados"]:
        s.rollback()
        raise db.XsiiError(409, "No hay nada para cargar: todos los conceptos ya existían en el catálogo.")
    texto, cantidades = modulo.movimiento(carga)
    db.xsii_registrar_carga_asistida(s, ctx.pid, actor, codigo, POR_CODIGO[codigo].nombre, None, "", texto,
                                     cantidades)
    return carga
