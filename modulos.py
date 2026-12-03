"""Catálogo de módulos habilitables por sindicato.

El admin de plataforma elige, por sindicato, qué módulos tiene disponibles
(pensado para distintos modelos comerciales -- no todos los sindicatos
adoptan todo). Eso controla qué tarjetas ve el trabajador y qué pestañas ve
el admin del sindicato. Ver Sindicato.modulos_habilitados en db.py.
"""

MODULOS = {
    "recibos": "Tu recibo",
    "aportes": "Mis aportes",
    "credencial": "Credencial",
    "capacitacion": "Capacitación",
    "noticias": "Noticias",
    "beneficios": "Beneficios",
    "notificaciones": "Notificaciones",
    "tramites": "Trámites",
    # Un solo módulo gatea todo lo relacionado a empleadores: el CRUD de
    # empresas, las notificaciones sindicato→empresa y los formularios de
    # trámites externos -- no hay sub-toggles.
    "empleadores": "Empleadores",
    # Piloto de RAG (ver PLAN_RAG_CONVENIO.md). Opt-in, fuera de
    # MODULOS_INICIALES: ningún sindicato lo estrena sin pedirlo.
    "convenio": "Consultas sobre el convenio",
    # Panel Sindical (docs/DASHBOARD.md). Opt-in, fuera de MODULOS_INICIALES.
    # A futuro se diferenciará STD (KPIs + gráficos) de PRO (además, el
    # explorador de datos), excluyentes entre sí -- por eso el gate del
    # explorador en main.py pasa por su propio helper
    # (_exigir_dashboard_detalle) y no por _exigir_modulo directo: cuando
    # existan los dos módulos, se cambia solo ese helper.
    "dashboard": "Panel Sindical",
    # Encuestas (SPRINT_ENCUESTAS.md). Opt-in, fuera de MODULOS_INICIALES:
    # ningún sindicato lo estrena sin pedirlo. Abre DOS secciones en
    # permisos.py -- armar la encuesta y leer los resultados no es lo mismo,
    # igual que en Trámites.
    "encuestas": "Encuestas",
    # "Tu día" (docs/chat/2026-10-24-pedido-tu-dia.md): la franja de clima y
    # datos útiles de la portada del afiliado. Prendido por defecto (está en
    # MODULOS_INICIALES): reemplazó al widget de datos útiles, que veían todos.
    "tu_dia": "Tu día en la portada",
    # Grilla salarial y texto del convenio en la app del afiliado
    # (PLAN_CONVENIO_ESCALAS.md, D42). Opt-in, fuera de MODULOS_INICIALES; el
    # convenio que ve cada sindicato lo asigna plataforma (Sindicato.convenio_grilla).
    "grilla_convenio": "Grilla salarial y convenio",
    # Afiliación en línea por delegado (PLAN_AFILIACION_ONLINE.md, A1). Opt-in,
    # fuera de MODULOS_INICIALES: el delegado muestra un QR, la persona completa
    # el proceso y la solicitud llega a la bandeja «Afiliaciones» del panel.
    "afiliacion_online": "Afiliación en línea",
    # Eventos (PLAN_EVENTOS.md, E1): entradas con QR, cobro por MercadoPago o
    # gratuitas, y control de acceso. Opt-in, fuera de MODULOS_INICIALES.
    "eventos": "Eventos",
}

# Lo que existe HOY, para dar de alta un sindicato nuevo con todo tildado
# por default, y para el grandfathering de los sindicatos que ya existían
# antes de este sistema (ver migración b... tabla de módulos).
MODULOS_INICIALES = [
    "recibos", "aportes", "credencial", "capacitacion", "noticias", "beneficios",
    "tu_dia",
]
