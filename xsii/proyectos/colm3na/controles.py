"""Un control por tarea del catálogo de Colm3na (PLAN_XSII.md, principio 1:
el estado se calcula, no se declara).

Cada función recibe `(s, sindicato_id)`, donde `s` es una sesión SQLModel YA
ABIERTA: regla del proyecto, un request tiene UNA sesión y ningún helper abre
la suya. Las consultas son agregadas y nunca traen columnas de bytes (para
saber si hay logo o contrato se pregunta por `octet_length`).

Tres clases de control (plan):
- **calculado**: sale de contar en la base.
- **confirmado**: lo afirma una persona. El control devuelve lo que pueda
  calcular (cifras) como `completa`, y la TAREA declara qué hay que confirmar
  (`Tarea.confirmacion`): el motor no la da por hecha hasta que llega la
  decisión `confirmada` (bloque 1).
- **mixto**: lo calculado manda y, además, la tarea lleva su `confirmacion`.

Un control nunca escribe y nunca falla por datos raros: si no puede saber,
dice que falta algo.
"""

from __future__ import annotations

from sqlalchemy import func, text
from sqlmodel import select

import correo
import cuit as cuit_mod
import fechas
import formato_ar
import modulos
import temas
import validador
from db import (
    Area, Beneficio, CampoTramite, Concepto, CuentaPanel, DocumentoConvenio,
    Empleador, Encuesta, Formula, GrillaSalarial, ListaSindicato, Noticia,
    Notificacion, PermisoArea, ReciboVerificado, Seccional, Sindicato,
    TipoTramite, TopeBaseImponible, Tramite, Trabajador, UsuarioSindicato,
    DestinoTipoTramite, ImplProyecto, ImplTarjeta,
)
from xsii.motor.estados import Control, grupo_detalle

# Los tres aportes de ley que crea el alta del sindicato (`db.crear_conceptos_universales`).
CODIGOS_DE_LEY = tuple(c["codigo"] for c in validador.CONCEPTOS_UNIVERSALES)

# Los controles que devuelven `detalle` (QUIÉNES o CUÁLES son lo contado). Solo
# estructura del sindicato: nada del padrón, de los recibos ni de personas afiliadas.
# Fail-closed: `test_xsii_detalle.py` compara esta lista con lo que de verdad
# devuelven los controles; un control nuevo con detalle se suma acá a conciencia.
CON_DETALLE = frozenset({
    "BAS-03", "BAS-04", "EST-01", "EST-02", "EST-03", "EST-04", "REC-03", "REC-05", "REC-08",
    "PAD-04", "PAD-05", "TRA-01", "COM-02", "COM-03", "COM-05", "COM-06",
})

# «Al menos N» formularios publicados (TRA-01): hoy, uno.
MINIMO_FORMULARIOS = 1


# ------------------------------------------------------------------ ayudas

def _n(s, consulta) -> int:
    """El entero de una consulta de conteo."""
    return int(s.exec(consulta).one() or 0)


def _grupos(*grupos) -> list:
    """El detalle de un control: grupos `(titulo, items)` o `(titulo, items, total)`;
    los vacíos no se dibujan. Solo ESTRUCTURA del sindicato (administradores,
    seccionales, áreas, módulos, formularios...): nunca afiliados del padrón, ni
    CUIL, ni nada de recibos. Un control que lo llena se suma a `CON_DETALLE`
    (test_xsii_detalle.py lo exige)."""
    salida = []
    for g in grupos:
        d = grupo_detalle(*g)
        if d["items"]:
            salida.append(d)
    return salida


def _completa(resumen, cifras=None, detalle=None) -> Control:
    return Control("completa", resumen, cifras or {}, detalle=list(detalle or []))


def _con_avisos(resumen, avisos, cifras=None, detalle=None) -> Control:
    return Control("observaciones", resumen, cifras or {}, faltan=list(avisos), detalle=list(detalle or []))


def _incompleta(resumen, faltan, cifras=None, en_curso=False, detalle=None) -> Control:
    return Control("incompleta", resumen, cifras or {}, faltan=list(faltan), en_curso=en_curso,
                   detalle=list(detalle or []))


def _nombre(valor, vacio="(sin nombre cargado)") -> str:
    return (valor or "").strip() or vacio


def _sindicato(s, sid):
    """Columnas livianas del sindicato (sin bytes); None si no existe.

    `tablero.armar` la lee una vez y la deja en `s.info` para los controles
    que la usan; un control llamado solo la consulta."""
    guardada = s.info.get("xsii_sindicato")
    if guardada is not None and guardada[0] == sid:
        return guardada[1]
    return _leer_sindicato(s, sid)


def _leer_sindicato(s, sid):
    return s.execute(select(
        Sindicato.nombre, Sindicato.cuit, Sindicato.modulos_habilitados,
        Sindicato.color_base, Sindicato.color_primario, Sindicato.color_acento,
        Sindicato.color_secundario, Sindicato.clausula_confidencialidad,
        Sindicato.convenio_grilla,
        func.coalesce(func.octet_length(Sindicato.logo_datos), 0),
        func.coalesce(func.octet_length(Sindicato.contrato_datos), 0),
    ).where(Sindicato.id == sid)).first()


def _plural(n, uno, varios) -> str:
    return f"{formato_ar.miles(n)} {uno if n == 1 else varios}"


# -------------------------------------------------------------------- Base

def bas_01(s, sid) -> Control:
    fila = _sindicato(s, sid)
    if not fila:
        return _incompleta("El sindicato no existe.", ["Dar de alta el sindicato"])
    faltan = []
    if not (fila[0] or "").strip():
        faltan.append("Falta el nombre del sindicato")
    if not (fila[1] or "").strip():
        faltan.append("Falta el CUIT del sindicato")
    elif not cuit_mod.es_valido(fila[1], cuit_mod.EMPRESA):
        faltan.append("El CUIT del sindicato no es válido")
    if faltan:
        return _incompleta("La ficha del sindicato está incompleta.", faltan)
    return _completa("El sindicato está dado de alta, con nombre y CUIT válido.")


def bas_02(s, sid) -> Control:
    fila = _sindicato(s, sid)
    if not fila:
        return _incompleta("El sindicato no existe.", ["Dar de alta el sindicato"])
    logo = int(fila[9] or 0)
    if not logo:
        return _incompleta("Falta cargar el logo.", ["Cargar el logo del sindicato"],
                           {"logo": 0})
    avisos = [a["aviso"] for a in temas.prueba_de_lectura(fila[3], fila[4], fila[5], fila[6])]
    if avisos:
        return _con_avisos("Logo cargado; algunos colores se leen mal.", avisos,
                           {"logo": 1, "avisos_de_lectura": len(avisos)})
    return _completa("Logo cargado y colores legibles.", {"logo": 1, "avisos_de_lectura": 0})


def bas_03(s, sid) -> Control:
    fila = _sindicato(s, sid)
    habilitados = [m for m in ((fila[2] if fila else None) or []) if isinstance(m, str) and m in modulos.MODULOS]
    sin = [n for m, n in modulos.MODULOS.items() if m not in habilitados]
    return _completa(
        f"Tiene {_plural(len(habilitados), 'módulo habilitado', 'módulos habilitados')}.",
        {"modulos_habilitados": len(habilitados), "modulos_del_catalogo": len(modulos.MODULOS)},
        _grupos(("Módulos contratados", [modulos.MODULOS[m] for m in modulos.MODULOS if m in habilitados]),
                ("Módulos del catálogo sin contratar", sin)))


def bas_04(s, sid) -> Control:
    # La bandera de clave transitoria vive en la CUENTA de la persona
    # (CuentaPanel), no en la fila del usuario: ver CLAUDE.md, «Alta de
    # administradores y clave inicial». Un Super Admin SIN cuenta no eligió
    # clave: cuenta como pendiente, no desaparece.
    filas = s.execute(
        select(CuentaPanel.id, CuentaPanel.debe_cambiar_clave, UsuarioSindicato.nombre)
        .select_from(UsuarioSindicato)
        .join(CuentaPanel, CuentaPanel.cuil == UsuarioSindicato.cuil, isouter=True)
        .where(UsuarioSindicato.sindicato_id == sid,
               UsuarioSindicato.activo == True,           # noqa: E712
               UsuarioSindicato.es_super_admin == True)   # noqa: E712
        .order_by(UsuarioSindicato.nombre, UsuarioSindicato.id)
    ).all()
    activos = len(filas)
    con_clave_propia = sum(1 for cuenta_id, debe, _n in filas if cuenta_id is not None and not debe)
    cifras = {"super_admins_activos": activos, "con_clave_propia": con_clave_propia,
              "pendientes_de_clave": activos - con_clave_propia}
    # Nombre y si ya eligió su clave; nunca el CUIL ni el usuario de ingreso.
    detalle = _grupos(("Administradores principales activos", [
        _nombre(n) + (" · clave propia" if cuenta_id is not None and not debe
                      else " · todavía con la clave inicial")
        for cuenta_id, debe, n in filas]))
    if con_clave_propia:
        return _completa("Hay un administrador que ya eligió su clave.", cifras, detalle)
    if activos:
        return _incompleta("El administrador todavía no eligió su clave.",
                           ["Entrar al panel y elegir la clave propia"], cifras, en_curso=True,
                           detalle=detalle)
    return _incompleta("No hay ningún administrador.",
                       ["Crear el primer administrador del sindicato"], cifras)


def bas_05(s, sid) -> Control:
    canal = 1 if correo.habilitado() else 0
    cifras = {"canal_de_mail": canal}
    if not canal:
        return _con_avisos("Política de registro por confirmar.",
                           ["El canal de mail está apagado en este entorno"], cifras)
    return _completa("El canal de mail está prendido.", cifras)


def bas_06(s, sid) -> Control:
    fila = _sindicato(s, sid)
    if not fila:
        return _incompleta("El sindicato no existe.", ["Dar de alta el sindicato"])
    contrato, clausula = int(fila[10] or 0) > 0, bool(fila[7])
    cifras = {"contrato": int(contrato), "clausula": int(clausula)}
    if contrato and clausula:
        return _completa("Contrato cargado y cláusula marcada.", cifras)
    faltan = []
    if not contrato:
        faltan.append("Cargar el contrato firmado")
    if not clausula:
        faltan.append("Marcar la cláusula de confidencialidad")
    return _incompleta("Falta el contrato o la cláusula.", faltan, cifras, en_curso=contrato or clausula)


# ------------------------------------------------------------- Estructura

def est_01(s, sid) -> Control:
    filas = s.execute(select(Seccional.nombre, Seccional.ve_todas).where(
        Seccional.sindicato_id == sid).order_by(Seccional.nombre, Seccional.id)).all()
    total = len(filas)
    sede = sum(1 for _n_, ve in filas if ve)
    cifras = {"seccionales": total, "con_alcance_total": sede}
    detalle = _grupos(("Seccionales", [_nombre(n) + (" · ve todo el sindicato" if ve else "")
                                       for n, ve in filas]))
    if not total:
        return _incompleta("Todavía no hay seccionales.", ["Cargar las seccionales (y Sede Central)"], cifras)
    # Mixto: que la lista coincida con la del sindicato lo confirma una
    # persona (`Tarea.confirmacion`).
    avisos = []
    if not sede:
        avisos.append("Ninguna seccional ve todas las demás (Sede Central)")
    resumen = f"Hay {_plural(total, 'seccional', 'seccionales')}."
    return _con_avisos(resumen, avisos, cifras, detalle) if avisos else _completa(resumen, cifras, detalle)


def est_02(s, sid) -> Control:
    filas = s.execute(select(Seccional.precision_geo, Seccional.latitud, Seccional.nombre).where(
        Seccional.sindicato_id == sid).order_by(Seccional.nombre, Seccional.id)).all()
    total = len(filas)
    if not total:
        return _incompleta("No hay seccionales para ubicar.", ["Cargar las seccionales primero"],
                           {"seccionales": 0, "ubicadas": 0})
    nombres_sin = [n for p, lat, n in filas if lat is None or p == "sin_geo"]
    nombres_aprox = [n for p, lat, n in filas if lat is not None and p == "aproximada"]
    sin_ubicar, aproximadas = len(nombres_sin), len(nombres_aprox)
    cifras = {"seccionales": total, "sin_ubicar": sin_ubicar, "aproximadas": aproximadas,
              "ubicadas": total - sin_ubicar}
    detalle = _grupos(("Sin ubicar en el mapa", [_nombre(n) for n in nombres_sin]),
                      ("Con ubicación aproximada", [_nombre(n) for n in nombres_aprox]))
    if sin_ubicar:
        return _incompleta(f"{formato_ar.miles(sin_ubicar)} de {formato_ar.miles(total)} seccionales sin ubicar.",
                           ["Ubicar las seccionales pendientes en el mapa"], cifras,
                           en_curso=sin_ubicar < total, detalle=detalle)
    if aproximadas:
        return _con_avisos("Todas ubicadas; algunas de forma aproximada.",
                           [f"{formato_ar.miles(aproximadas)} con ubicación aproximada (el globo no está en la puerta)"],
                           cifras, detalle)
    return _completa("Todas las seccionales están ubicadas.", cifras)


def _etiqueta_area(nombre, seccional) -> str:
    return _nombre(nombre) + (f" · {seccional.strip()}" if (seccional or "").strip() else "")


def est_03(s, sid) -> Control:
    # El nombre de la seccional viaja en la misma consulta (sin una segunda).
    areas_c = s.execute(select(Area.id, Area.nombre, Seccional.nombre).select_from(Area).join(
        Seccional, Seccional.id == Area.seccional_id, isouter=True).where(
        Area.sindicato_id == sid, Area.activo == True).order_by(Area.nombre, Area.id)).all()   # noqa: E712
    areas = [(a, n) for a, n, _sec in areas_c]
    seccional_de = {a: sec for a, _n_, sec in areas_c}
    cifras = {"areas_activas": len(areas)}
    if not areas:
        return _incompleta("Todavía no hay áreas.", ["Crear las áreas con sus permisos"], cifras)
    con_permiso = {r[0] for r in s.execute(select(PermisoArea.area_id).where(
        PermisoArea.area_id.in_([a[0] for a in areas])).distinct()).all()}
    sin = [a[1] for a in areas if a[0] not in con_permiso]
    cifras["sin_permisos"] = len(sin)
    detalle = _grupos(
        ("Áreas activas", [_etiqueta_area(n, seccional_de.get(a)) for a, n in areas]),
        ("Áreas sin permisos", [_etiqueta_area(n, seccional_de.get(a)) for a, n in areas
                                if a not in con_permiso]))
    if sin:
        return _incompleta(f"{_plural(len(sin), 'área sin permisos', 'áreas sin permisos')}.",
                           [f"Dar permisos al área «{n}»" for n in sin[:10]], cifras,
                           en_curso=len(sin) < len(areas), detalle=detalle)
    return _completa("Todas las áreas activas tienen permisos.", cifras, detalle)


def est_04(s, sid) -> Control:
    areas = s.execute(select(Area.id, Area.nombre).where(
        Area.sindicato_id == sid, Area.activo == True)).all()    # noqa: E712
    if not areas:
        return _incompleta("No hay áreas con usuarios.", ["Crear las áreas primero"],
                           {"areas_activas": 0})
    # Las que RECIBEN trámites: destino por defecto o mapeadas por seccional.
    recibe = {r[0] for r in s.execute(
        select(TipoTramite.area_destino_default_id).where(
            TipoTramite.sindicato_id == sid, TipoTramite.area_destino_default_id.is_not(None))).all()}
    recibe |= {r[0] for r in s.execute(
        select(DestinoTipoTramite.area_id).select_from(DestinoTipoTramite).join(
            TipoTramite, TipoTramite.id == DestinoTipoTramite.tipo_tramite_id).where(
            TipoTramite.sindicato_id == sid)).all()}
    # Un destino que es un área inactiva no cuenta (no atiende a nadie); si
    # ningún formulario apunta a un área activa, se exige un usuario en cada
    # área activa.
    activas_que_reciben = [a for a in areas if a[0] in recibe]
    exigidas = activas_que_reciben or list(areas)
    con_usuario = {r[0] for r in s.execute(select(UsuarioSindicato.area_id).where(
        UsuarioSindicato.sindicato_id == sid, UsuarioSindicato.activo == True,   # noqa: E712
        UsuarioSindicato.area_id.is_not(None)).distinct()).all()}
    sin = [a[1] for a in exigidas if a[0] not in con_usuario]
    # Nombre y área de quienes siguen con la clave inicial (nunca el CUIL).
    pendientes = s.execute(
        select(UsuarioSindicato.nombre, Area.nombre).select_from(UsuarioSindicato).join(
            CuentaPanel, CuentaPanel.cuil == UsuarioSindicato.cuil).join(
            Area, Area.id == UsuarioSindicato.area_id, isouter=True).where(
            UsuarioSindicato.sindicato_id == sid, UsuarioSindicato.activo == True,   # noqa: E712
            UsuarioSindicato.area_id.is_not(None), CuentaPanel.debe_cambiar_clave == True)   # noqa: E712
        .order_by(UsuarioSindicato.nombre, UsuarioSindicato.id)).all()
    transitorias = len(pendientes)
    cifras = {"areas_exigidas": len(exigidas), "areas_sin_usuario": len(sin),
              "usuarios_con_clave_transitoria": transitorias}
    detalle = _grupos(
        ("Áreas sin ningún usuario", [_nombre(n) for n in sin]),
        ("Usuarios con la clave inicial", [f"{_nombre(n)} · {_nombre(a, 'sin área')}" for n, a in pendientes]))
    if sin:
        return _incompleta(f"{_plural(len(sin), 'área sin usuario', 'áreas sin usuario')}.",
                           [f"Dar de alta un usuario en «{n}»" for n in sin[:10]], cifras,
                           en_curso=len(sin) < len(exigidas), detalle=detalle)
    if transitorias:
        return _con_avisos("Cada área tiene usuario; algunos no eligieron su clave.",
                           [f"{formato_ar.miles(transitorias)} usuarios todavía con la clave inicial"], cifras,
                           detalle)
    return _completa("Cada área que recibe trámites tiene un usuario activo.", cifras)


# ---------------------------------------------------------------- Recibos

def rec_01(s, sid) -> Control:
    # Los recibos de muestra no entran al sistema (diferencia 1 del plan): se
    # reciben por la Mesa y lo confirma una persona (`Tarea.confirmacion`).
    return _completa("Los recibos de muestra llegan por la Mesa.")


def rec_02(s, sid) -> Control:
    conceptos = {r[0] for r in s.execute(select(Concepto.codigo).where(
        Concepto.sindicato_id == sid, Concepto.cuit_empleador.is_(None),
        Concepto.codigo.in_(CODIGOS_DE_LEY))).all()}
    reglas = {r[0] for r in s.execute(select(Formula.target).where(
        Formula.sindicato_id == sid, Formula.activa == True,     # noqa: E712
        Formula.target.in_(CODIGOS_DE_LEY))).all()}
    cifras = {"conceptos_de_ley": len(conceptos), "reglas_de_ley": len(reglas),
              "esperados": len(CODIGOS_DE_LEY)}
    faltan = [f"{c}: " + ("falta el concepto" if c not in conceptos else "falta la regla")
              for c in CODIGOS_DE_LEY if c not in conceptos or c not in reglas]
    if faltan:
        return _incompleta("Faltan aportes de ley.", faltan, cifras,
                           en_curso=bool(conceptos or reglas))
    return _completa("Jubilación, PAMI y obra social están con sus reglas.", cifras)


def rec_03(s, sid) -> Control:
    cuotas = s.execute(select(Concepto.codigo, Concepto.nombre).where(
        Concepto.sindicato_id == sid, Concepto.tipo == "descuento",
        Concepto.categoria_sindical == "afiliacion", Concepto.cuit_empleador.is_(None))
        .order_by(Concepto.codigo)).all()
    solidarios = _n(s, select(func.count()).select_from(Concepto).where(
        Concepto.sindicato_id == sid, Concepto.categoria_sindical == "convenio",
        Concepto.cuit_empleador.is_(None)))
    codigos = [c[0] for c in cuotas]
    con_regla = 0
    if codigos:
        con_regla = len({r[0] for r in s.execute(select(Formula.target).where(
            Formula.sindicato_id == sid, Formula.activa == True,     # noqa: E712
            Formula.target.in_(codigos))).all()})
    cifras = {"conceptos_de_afiliacion": len(codigos), "con_regla": con_regla,
              "conceptos_solidarios": solidarios}
    detalle = _grupos(("Conceptos de cuota sindical", [f"{c[0]} · {_nombre(c[1])}" for c in cuotas]))
    if not codigos:
        return _incompleta("No hay un concepto de cuota sindical.",
                           ["Crear el concepto de afiliación"], cifras)
    if not con_regla:
        return _incompleta("La cuota sindical no tiene regla.",
                           ["Cargar la regla de control de la cuota"], cifras, en_curso=True,
                           detalle=detalle)
    return _completa("La cuota sindical tiene su concepto y su regla.", cifras, detalle)


def rec_04(s, sid) -> Control:
    propios = _n(s, select(func.count()).select_from(Concepto).where(
        Concepto.sindicato_id == sid, Concepto.codigo.not_in(CODIGOS_DE_LEY)))
    pendientes = _n(s, select(func.count()).select_from(Concepto).where(
        Concepto.sindicato_id == sid, Concepto.pendiente_revision == True))    # noqa: E712
    cifras = {"conceptos": propios, "pendientes_de_revision": pendientes}
    if not propios:
        return _incompleta("No hay conceptos de los recibos de muestra.",
                           ["Leer los recibos de muestra con Aprendizaje"], cifras)
    if pendientes:
        return _incompleta(f"{_plural(pendientes, 'concepto pendiente', 'conceptos pendientes')} de revisión.",
                           ["Revisar los conceptos pendientes"], cifras,
                           en_curso=pendientes < propios)
    return _completa("Ningún concepto está pendiente de revisión.", cifras)


def rec_05(s, sid) -> Control:
    reglas = s.execute(select(Formula.id, Formula.target, Formula.expr, Formula.tolerancia,
                              Formula.fecha_desde, Formula.fecha_hasta, Formula.descripcion).where(
        Formula.sindicato_id == sid, Formula.activa == True).order_by(Formula.target, Formula.id)).all()    # noqa: E712
    propias = [r for r in reglas if r[1] not in CODIGOS_DE_LEY]
    cifras = {"reglas": len(reglas), "reglas_propias": len(propias)}
    etiqueta = lambda r: f"{r[1]}" + (f" · {r[6].strip()}" if (r[6] or "").strip() else "")   # noqa: E731
    if not propias:
        return _incompleta("Solo están las reglas de los aportes de ley.",
                           ["Cargar las reglas de control de los conceptos del sindicato"], cifras,
                           detalle=_grupos(("Reglas de aportes de ley", [etiqueta(r) for r in reglas])))
    rotas = [r for r in reglas if validador.error_de_expresion(r[2])]
    altas = [r for r in reglas if validador.texto_tolerancia_alta(r[3])]
    superpuestas = set()
    por_regla: dict = {}
    for r in reglas:
        por_regla.setdefault(r[1], []).append(r)
    for grupo in por_regla.values():
        for i, a in enumerate(grupo):
            for b in grupo[i + 1:]:
                if validador.rangos_se_superponen(a[4], a[5], b[4], b[5]):
                    superpuestas.add(a[1])
    cifras.update({"con_error": len(rotas), "tolerancia_alta": len(altas),
                   "con_vigencias_superpuestas": len(superpuestas)})
    detalle = _grupos(("Reglas propias del sindicato", [etiqueta(r) for r in propias]),
                      ("Reglas de aportes de ley", [etiqueta(r) for r in reglas if r[1] in CODIGOS_DE_LEY]),
                      ("Reglas que no se pueden evaluar", [etiqueta(r) for r in rotas]))
    faltan = ([f"La regla de {r[1]} no evalúa" for r in rotas]
              + [f"Vigencias superpuestas en {t}" for t in sorted(superpuestas)])
    if faltan:
        return _incompleta("Hay reglas con problemas.", faltan, cifras, en_curso=True, detalle=detalle)
    # Conceptos de descuento ya revisados que ninguna regla vigente controla:
    # no bloquea (puede ser a propósito), pero se ve.
    hoy_mes = fechas.hoy().strftime("%Y-%m")
    con_regla = {r[1] for r in reglas
                 if (not r[4] or r[4][:7] <= hoy_mes) and (not r[5] or r[5][:7] >= hoy_mes)}
    descuentos = [c[0] for c in s.execute(select(Concepto.codigo).where(
        Concepto.sindicato_id == sid, Concepto.tipo == "descuento",
        Concepto.pendiente_revision == False,                   # noqa: E712
        Concepto.cuit_empleador.is_(None))).all()]
    sin_regla = [c for c in descuentos if c not in con_regla]
    cifras["descuentos_sin_regla"] = len(sin_regla)
    avisos = [f"Tolerancia alta en {r[1]} ($ {r[3]:,.0f})".replace(",", ".") for r in altas]
    if sin_regla:
        avisos.append(f"{_plural(len(sin_regla), 'concepto de descuento revisado sin regla vigente', 'conceptos de descuento revisados sin regla vigente')}: "
                      + ", ".join(sorted(sin_regla)[:10]))
    if avisos:
        return _con_avisos("Las reglas evalúan; hay cosas para mirar.", avisos, cifras, detalle)
    return _completa("Todas las reglas evalúan y no se pisan.", cifras, detalle)


def rec_06(s, sid) -> Control:
    # Los topes son de plataforma, no del sindicato. Se controla que haya uno
    # vigente hoy y que cubra los períodos de los recibos ya verificados; los
    # de la muestra (REC-01) no están en el sistema todavía.
    topes = s.execute(select(TopeBaseImponible.vigencia_desde, TopeBaseImponible.estado)).all()
    cifras = {"topes_cargados": len(topes)}
    if not topes:
        return _incompleta("No hay topes de base imponible cargados.",
                           ["Cargar los topes en plataforma"], cifras)
    hoy = fechas.hoy().strftime("%Y-%m")
    vigente = max((t for t in topes if t[0] <= hoy), key=lambda t: t[0], default=None)
    if vigente is None:
        return _incompleta("No hay un tope vigente para el período actual.",
                           ["Cargar el tope vigente en plataforma"], cifras)
    primero = min(t[0] for t in topes)
    menor = s.exec(select(func.min(ReciboVerificado.periodo)).where(
        ReciboVerificado.sindicato_id == sid, ReciboVerificado.periodo != "")).one()
    if menor and menor[:7] < primero:
        return _incompleta("Hay recibos de períodos sin tope cargado.",
                           [f"Cargar topes desde {menor[:7]}"], cifras)
    if vigente[1] not in ("verificado", "derivado"):
        return _con_avisos("Hay tope vigente, pero no está verificado.",
                           [f"El tope vigente desde {vigente[0]} figura como «{vigente[1]}»"], cifras)
    return _completa("Hay tope de base imponible vigente.", cifras)


def rec_07(s, sid) -> Control:
    # Diferencia 1 del plan: hoy no existe una puerta de control para el
    # equipo (validar un lote de muestra sin identidad). Hasta que se
    # construya (bloque 4), no hay de dónde calcularlo.
    return _incompleta("Todavía no existe la puerta para validar el lote de muestra sin identidad.",
                       ["La herramienta todavía no existe (se construye en el bloque 4)"])


def rec_08(s, sid) -> Control:
    fila = _sindicato(s, sid)
    convenio = (fila[8] if fila else "") or ""
    if not convenio:
        return _incompleta("El sindicato no tiene un convenio asignado.",
                           ["Asignar el convenio en la ficha del sindicato"], {"convenio_asignado": 0})
    periodos = [r[0] for r in s.execute(select(GrillaSalarial.periodo).where(
        GrillaSalarial.convenio == convenio, GrillaSalarial.estado == "publicada")
        .order_by(GrillaSalarial.periodo.desc())).all()]
    publicadas = len(periodos)
    cifras = {"convenio_asignado": 1, "grillas_publicadas": publicadas}
    if not publicadas:
        return _incompleta("No hay una grilla salarial publicada.",
                           ["Publicar la grilla del convenio"], cifras)
    return _completa("Convenio asignado y grilla publicada.", cifras,
                     _grupos(("Convenio asignado", [convenio]),
                             ("Períodos con grilla publicada", periodos)))


# ----------------------------------------------------------------- Padrón

def pad_01(s, sid) -> Control:
    return _completa("La planilla del padrón llega por la Mesa.")


def pad_02(s, sid) -> Control:
    activos = _n(s, select(func.count()).select_from(Trabajador).where(
        Trabajador.sindicato_id == sid, Trabajador.activo == True))    # noqa: E712
    sin_seccional = _n(s, select(func.count()).select_from(Trabajador).where(
        Trabajador.sindicato_id == sid, Trabajador.activo == True,     # noqa: E712
        Trabajador.seccional_id.is_(None)))
    hay_seccionales = _n(s, select(func.count()).select_from(Seccional).where(
        Seccional.sindicato_id == sid)) > 0
    # Una sola consulta agrupada, por sindicato. Solo cantidades: nunca quiénes son.
    sin_domicilio, sin_mail = (int(x or 0) for x in s.execute(text(
        "SELECT count(*) FILTER (WHERE coalesce(c.provincia, '') = '' OR coalesce(c.localidad, '') = ''), "
        "count(*) FILTER (WHERE coalesce(c.mail, '') = '' AND coalesce(c.mail_padron, '') = '') "
        "FROM trabajador t JOIN cuentatrabajador c ON c.cuil = t.cuil "
        "WHERE t.sindicato_id = :sid AND t.activo"), {"sid": sid}).one())
    cifras = {"afiliados_activos": activos, "sin_seccional": sin_seccional,
              "sin_domicilio": sin_domicilio, "sin_mail": sin_mail}
    if not activos:
        return _incompleta("El padrón está vacío.", ["Cargar el padrón"], cifras)
    avisos = []
    if sin_domicilio:
        avisos.append(f"{_plural(sin_domicilio, 'afiliado sin domicilio completo', 'afiliados sin domicilio completo')} (provincia o localidad)")
    if sin_mail:
        avisos.append(f"{_plural(sin_mail, 'afiliado sin mail', 'afiliados sin mail')}")
    if hay_seccionales and sin_seccional:
        avisos.append(f"{_plural(sin_seccional, 'afiliado sin seccional', 'afiliados sin seccional')}")
    resumen = f"Hay {_plural(activos, 'afiliado cargado', 'afiliados cargados')}."
    return _con_avisos(resumen, avisos, cifras) if avisos else _completa(resumen, cifras)


def pad_03(s, sid) -> Control:
    activos = _n(s, select(func.count()).select_from(Trabajador).where(
        Trabajador.sindicato_id == sid, Trabajador.activo == True))    # noqa: E712
    if not activos:
        return _incompleta("No hay padrón para ubicar.", ["Cargar el padrón primero"],
                           {"afiliados_activos": 0, "pendientes_de_ubicar": 0})
    # Mismo criterio que `db.trabajadores_sin_geo`: sin coordenadas y con
    # localidad (sin localidad no hay nada que geocodificar). Solo el conteo.
    pendientes = int(s.execute(text(
        "SELECT count(*) FROM trabajador t JOIN cuentatrabajador c ON c.cuil = t.cuil "
        "WHERE t.sindicato_id = :sid AND t.activo AND c.latitud IS NULL AND c.localidad != ''"),
        {"sid": sid}).scalar() or 0)
    cifras = {"afiliados_activos": activos, "pendientes_de_ubicar": pendientes}
    if pendientes:
        return _con_avisos("Hay domicilios sin ubicar en el mapa.",
                           [f"{_plural(pendientes, 'domicilio pendiente', 'domicilios pendientes')} de ubicar"], cifras)
    return _completa("Todos los domicilios con localidad están ubicados.", cifras)


def pad_04(s, sid) -> Control:
    # Mismo criterio que `db.importar_cuits_de_conceptos`: se compara
    # normalizado, contra TODOS los empleadores (también los dados de baja:
    # el botón de importar no los vuelve a crear) y se descartan los CUIT de
    # concepto que no cumplen el módulo 11.
    emp = s.execute(select(Empleador.cuit, Empleador.razon_social, Empleador.activo).where(
        Empleador.sindicato_id == sid).order_by(Empleador.razon_social, Empleador.id)).all()
    todos = {cuit_mod.normalizar(r[0]) for r in emp}
    activos = sum(1 for r in emp if r[2])
    de_conceptos = {cuit_mod.normalizar(r[0]) for r in s.execute(select(Concepto.cuit_empleador).where(
        Concepto.sindicato_id == sid, Concepto.cuit_empleador.is_not(None)).distinct()).all()}
    de_conceptos.discard("")
    validos = {c for c in de_conceptos if cuit_mod.es_valido(c)}
    sin_importar = validos - todos
    cifras = {"empleadores": activos, "cuit_de_conceptos_sin_importar": len(sin_importar),
              "cuit_de_conceptos_invalidos": len(de_conceptos) - len(validos)}
    # Solo la razón social (una empresa, no una persona afiliada).
    detalle = _grupos(("Empleadores cargados", [_nombre(r[1], "(sin razón social)") for r in emp if r[2]]))
    if not activos:
        return _incompleta("Todavía no hay empleadores.", ["Dar de alta los empleadores"], cifras)
    if sin_importar:
        return _con_avisos("Hay empleadores; faltan algunos de los conceptos.",
                           [f"{_plural(len(sin_importar), 'CUIT de un concepto', 'CUIT de conceptos')} sin dar de alta como empleador"],
                           cifras, detalle)
    return _completa("Hay empleadores cargados.", cifras, detalle)


def _plantillas_pedidas(s, sid) -> set:
    """Las plantillas de lista que nombran los formularios publicados, en los
    requisitos y en las validaciones de sus campos."""
    pedidas: set = set()

    def mirar(validaciones):
        for v in validaciones or []:
            if isinstance(v, dict) and v.get("origen") == "lista" and v.get("lista"):
                pedidas.add(v["lista"])

    publicados = s.execute(select(TipoTramite.id, TipoTramite.requisitos).where(
        TipoTramite.sindicato_id == sid, TipoTramite.activo == True,        # noqa: E712
        TipoTramite.borrador == False)).all()                               # noqa: E712
    for _, requisitos in publicados:
        mirar(requisitos)
    if publicados:
        for (validaciones,) in s.execute(select(CampoTramite.validaciones).where(
                CampoTramite.tipo_tramite_id.in_([p[0] for p in publicados]),
                CampoTramite.retirado == False)).all():                      # noqa: E712
            mirar(validaciones)
    return pedidas


def pad_05(s, sid) -> Control:
    filas = s.execute(select(ListaSindicato.plantilla, ListaSindicato.nombre).where(
        ListaSindicato.sindicato_id == sid).order_by(ListaSindicato.nombre, ListaSindicato.id)).all()
    cargadas = {r[0] for r in filas}
    pedidas = _plantillas_pedidas(s, sid)
    faltan = sorted(pedidas - cargadas)
    cifras = {"listas_cargadas": len(cargadas), "plantillas_pedidas": len(pedidas),
              "plantillas_sin_cargar": len(faltan)}
    # Los nombres de las listas (no sus filas, que tienen datos de afiliados).
    detalle = _grupos(("Listas cargadas", [f"{_nombre(n)} ({p})" for p, n in filas]),
                      ("Listas que piden los formularios y faltan", faltan))
    if faltan:
        return _incompleta("Los formularios piden listas que no están cargadas.",
                           [f"Cargar la lista «{p}»" for p in faltan], cifras, en_curso=bool(cargadas),
                           detalle=detalle)
    if not cargadas:
        return _incompleta("No hay ninguna lista cargada.", ["Cargar las listas del sindicato"], cifras)
    return _completa("Las listas que piden los formularios están cargadas.", cifras, detalle)


# --------------------------------------------------------------- Trámites

def tra_01(s, sid) -> Control:
    filas = s.execute(select(TipoTramite.id, TipoTramite.activo, TipoTramite.borrador,
                             TipoTramite.area_destino_default_id, TipoTramite.titulo, TipoTramite.codigo).where(
        TipoTramite.sindicato_id == sid).order_by(TipoTramite.titulo, TipoTramite.id)).all()
    publicados = [f for f in filas if f[1] and not f[2]]
    borradores = [f for f in filas if f[2]]
    con_campos = set()
    if publicados:
        con_campos = {r[0] for r in s.execute(select(CampoTramite.tipo_tramite_id).where(
            CampoTramite.tipo_tramite_id.in_([f[0] for f in publicados]),
            CampoTramite.retirado == False,                               # noqa: E712
            CampoTramite.tipo_dato != "separador").distinct()).all()}
    validos = [f for f in publicados if f[3] is not None and f[0] in con_campos]
    cifras = {"publicados": len(publicados), "validos": len(validos), "borradores": len(borradores)}
    etiq = lambda f: f"{_nombre(f[4])} ({f[5]})" if (f[5] or "").strip() else _nombre(f[4])   # noqa: E731
    ids_validos = {f[0] for f in validos}
    detalle = _grupos(
        ("Formularios publicados y completos", [etiq(f) for f in validos]),
        ("Publicados sin área de destino o sin campos", [etiq(f) for f in publicados if f[0] not in ids_validos]),
        ("Formularios en borrador", [etiq(f) for f in borradores]))
    if len(validos) < MINIMO_FORMULARIOS:
        faltan = ["Publicar al menos un formulario con área de destino y campos"]
        return _incompleta("Todavía no hay formularios publicados.", faltan, cifras,
                           en_curso=bool(filas), detalle=detalle)
    avisos = []
    if borradores:
        avisos.append(f"{_plural(len(borradores), 'formulario en borrador', 'formularios en borrador')}")
    if len(validos) < len(publicados):
        avisos.append("Hay formularios publicados sin área de destino o sin campos")
    if avisos:
        return _con_avisos(f"Hay {_plural(len(validos), 'formulario publicado', 'formularios publicados')}.",
                           avisos, cifras, detalle)
    return _completa(f"Hay {_plural(len(validos), 'formulario publicado', 'formularios publicados')}.", cifras,
                     detalle)


def tra_02(s, sid) -> Control:
    estados = dict(s.execute(select(Tramite.estado, func.count()).where(
        Tramite.sindicato_id == sid).group_by(Tramite.estado)).all())
    total = sum(estados.values())
    cerrados = estados.get("terminado", 0)
    cifras = {"tramites": total, "terminados": cerrados}
    if cerrados:
        return _completa("Hay un trámite que recorrió todo el circuito.", cifras)
    if total:
        return _incompleta("Hay trámites iniciados, ninguno cerrado.",
                           ["Responder y cerrar un trámite de prueba"], cifras, en_curso=True)
    return _incompleta("Todavía no hay ningún trámite.", ["Iniciar un trámite de prueba como afiliado"], cifras)


# ---------------------------------------------------------- Comunicación

def com_01(s, sid) -> Control:
    return _completa("El modelo, la paleta y la foto se eligen en Apariencia.")


def com_02(s, sid) -> Control:
    hoy = fechas.hoy_texto()
    titulos = [r[0] for r in s.execute(select(Noticia.titulo).where(
        Noticia.sindicato_id == sid, Noticia.fecha_desde <= hoy, Noticia.fecha_hasta >= hoy)
        .order_by(Noticia.id.desc())).all()]
    n = len(titulos)
    if n:
        return _completa(f"Hay {_plural(n, 'noticia vigente', 'noticias vigentes')}.", {"vigentes": n},
                         _grupos(("Noticias vigentes", [_nombre(t) for t in titulos])))
    return _incompleta("No hay noticias vigentes.", ["Cargar al menos una noticia"], {"vigentes": 0})


def com_03(s, sid) -> Control:
    hoy = fechas.hoy_texto()
    rubros = [r[0] for r in s.execute(select(Beneficio.rubro).where(
        Beneficio.sindicato_id == sid, Beneficio.fecha_desde <= hoy, Beneficio.fecha_hasta >= hoy)
        .order_by(Beneficio.id.desc())).all()]
    n = len(rubros)
    if n:
        return _completa(f"Hay {_plural(n, 'beneficio vigente', 'beneficios vigentes')}.", {"vigentes": n},
                         _grupos(("Beneficios vigentes (por rubro)", [_nombre(t) for t in rubros])))
    return _incompleta("No hay beneficios vigentes.", ["Cargar al menos un beneficio"], {"vigentes": 0})


def com_04(s, sid) -> Control:
    n = _n(s, select(func.count()).select_from(Notificacion).where(
        Notificacion.sindicato_id == sid, Notificacion.origen == "manual",
        Notificacion.enviado_en != ""))
    if n:
        return _completa(f"Se envió {_plural(n, 'notificación', 'notificaciones')}.", {"enviadas": n})
    return _incompleta("Todavía no se envió ninguna notificación.",
                       ["Enviar la notificación de bienvenida"], {"enviadas": 0})


def com_05(s, sid) -> Control:
    docs = s.execute(select(DocumentoConvenio.titulo, DocumentoConvenio.tipo, DocumentoConvenio.estado).where(
        DocumentoConvenio.sindicato_id == sid, DocumentoConvenio.vigente == True)   # noqa: E712
        .order_by(DocumentoConvenio.id)).all()
    vigentes = len(docs)
    listos = sum(1 for d in docs if d[2] == "listo")
    cifras = {"documentos_vigentes": vigentes, "indexados": listos}
    detalle = _grupos(("Documentos vigentes", [
        f"{_nombre(t)} ({'acta' if tp == 'acta' else 'convenio'}, {'listo' if e == 'listo' else e or 'pendiente'})"
        for t, tp, e in docs]))
    if listos:
        return _completa("Hay un convenio vigente e indexado.", cifras, detalle)
    if vigentes:
        return _incompleta("El convenio todavía no terminó de indexarse.",
                           ["Esperar la indexación o reintentarla"], cifras, en_curso=True, detalle=detalle)
    return _incompleta("No hay un convenio cargado.", ["Cargar el convenio en PDF"], cifras)


def com_06(s, sid) -> Control:
    titulos = [r[0] for r in s.execute(select(Encuesta.titulo).where(
        Encuesta.sindicato_id == sid, Encuesta.publicada == True)     # noqa: E712
        .order_by(Encuesta.id.desc())).all()]
    n = len(titulos)
    if n:
        return _completa(f"Hay {_plural(n, 'encuesta publicada', 'encuestas publicadas')}.", {"publicadas": n},
                         _grupos(("Encuestas publicadas", [_nombre(t) for t in titulos])))
    return _incompleta("Todavía no se publicó ninguna encuesta.", ["Armar y publicar una encuesta"],
                       {"publicadas": 0})


# ----------------------------------------------------------------- Cierre

def cie_01(s, sid) -> Control:
    n = int(s.execute(text(
        "SELECT count(DISTINCT r.cuil) FROM reciboverificado r "
        "JOIN trabajador t ON t.cuil = r.cuil AND t.sindicato_id = r.sindicato_id "
        "WHERE r.sindicato_id = :sid AND t.registrado"), {"sid": sid}).scalar() or 0)
    if n:
        return _completa("Hay una cuenta registrada que verificó un recibo.", {"cuentas_con_recibo": n})
    return _incompleta("Ninguna cuenta registrada verificó un recibo todavía.",
                       ["Registrar un afiliado de prueba y verificar su recibo"], {"cuentas_con_recibo": 0})


def cie_02(s, sid) -> Control:
    # El robot por sindicato no existe todavía (ayuda 7 del plan).
    return _incompleta("Todavía no existe el robot que recorre cada rol del sindicato.",
                       ["La herramienta todavía no existe"])


def cie_03(s, sid) -> Control:
    # Una aprobación de la Mesa resuelta por el lado del sindicato. Hoy no se
    # distingue CUÁL es la de aceptación final: el bloque 5 las vincula.
    n = _n(s, select(func.count()).select_from(ImplTarjeta).join(
        ImplProyecto, ImplProyecto.id == ImplTarjeta.proyecto_id).where(
        ImplProyecto.sindicato_id == sid, ImplTarjeta.tipo == "aprobacion",
        ImplTarjeta.estado == "aprobada",     # una rechazada no es aceptación
        ImplTarjeta.resuelta_en != "", ImplTarjeta.resuelta_por_lado == "sindicato"))
    if n:
        return _completa("El sindicato resolvió una aprobación en la Mesa.", {"aprobaciones_resueltas": n})
    return _incompleta("El sindicato todavía no aceptó.",
                       ["Pedir la aceptación con una tarjeta de Aprobación en la Mesa"],
                       {"aprobaciones_resueltas": 0})
