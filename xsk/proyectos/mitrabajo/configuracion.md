---
proyecto: mitrabajo
nombre: Colm3na (MITRABAJOC)
repositorio: snavello/MITRABAJOC
entornos_dinamicos: pruebas, demo
entornos_destructivos: local, descartable
plazos_desde: 2026-12-01
registro_privado: si
reservado_desde: 2026-12-01
actualizado: 2026-12-02
---

# Etapa 0 — Configuración

**Registro privado.** Este repositorio es público. Con `registro_privado: si`, el detalle de todo hallazgo que no está verificado vive en el repositorio privado `snavello/colm3na-seguridad` y acá queda una **ficha reservada**: número, eje, estado, probabilidad, daño y complejidad, sin título, test ni cuerpo. Desde `reservado_desde` rige para todo lo nuevo; lo abierto de antes también se reserva. Cuando un hallazgo queda verificado, su detalle vuelve acá. El motor lo exige: un hallazgo abierto o nuevo sin reservar hace fallar la lectura del registro.

`plazos_desde` es el día en que se fijaron los plazos de corrección por nivel (7, 30 y 90 días para Crítico, Alto y Medio): el plazo de un hallazgo cuenta desde que se encontró o desde esa fecha, lo que sea más tarde.

Qué necesita XSK para correr sobre Colm3na. **Este archivo nombra la variable
o el lugar; los valores viven en `.env` (local) o en Render.** Estado:
`tengo` (disponible hoy), `falta` (hay que conseguirlo), `confirmar` (existe
pero hay que verificar que sirva para esto).

## Entornos y acceso

**Regla de los entornos (decisión K3, 2026-12-01).** Pruebas guarda datos
reales de implementación y no se rompe: ahí solo corren pedidos de lectura
(GET a rutas públicas y consultas a las API de configuración de los
proveedores). Lo que rompe datos o prueba lógica con escrituras (fuerza
bruta de ingresos, IDOR con escritura) corre en **local**: la app y Postgres en
Docker, con la demo y los lotes. La carga y lo que necesita la infraestructura
real corren en un **servicio descartable** de Render con su base, creado para
la corrida y borrado al terminar. Un test `destructivo: si` nunca va con
`entorno: pruebas` ni `demo`.

| Dato | Para qué | Dónde vive | Estado |
|---|---|---|---|
| URL de Pruebas y Demo | tests dinámicos | `entorno.URLS` en el código | tengo |
| Entorno objetivo por defecto | a cuál pega Code si no se dice | `.env` → `XSK_ENTORNO_OBJETIVO` (`pruebas`) | tengo |
| Dominio propio | perímetro, cookies, HSTS, CSP | a definir con SDN | falta |
| Base de Pruebas (External URL) | consultar en solo lectura el estado de los datos; nunca escribir ni limpiar | `.env` → `PRUEBAS_DATABASE_URL` | confirmar |
| Base de Demo (External URL) | ídem, solo lectura | `.env` → `DEMO_DATABASE_URL` | tengo |
| Poder recargar la base local | volver a un estado conocido tras un test destructivo (en local, nunca en Pruebas ni Demo) | `cargar_demo.py` + lotes | tengo |

## Cuentas para atacar (una por rol)

Las de la demo (`CLAUDE.md`, "Accesos de la demo") sirven en Pruebas y Demo
porque los datos son los mismos, y en local una vez cargada la demo. Faltan las que **no** existen a propósito:

| Cuenta | Rol | Estado |
|---|---|---|
| Plataforma (`PLATAFORMA_CUIT` + `PLATAFORMA_PASSWORD`) | admin de plataforma | tengo (`.env`) |
| Admin UOM, Admin Gastronómica, Admin Bancaria | Super Admin de tres sindicatos distintos (para aislamiento) | tengo |
| Admin de Seccional Rosario, Prensa Central, Prensa Córdoba | los tres roles del sindicato | tengo |
| Trabajador UOM, trabajador pluriempleo | afiliado | tengo |
| Empresa un sindicato, empresa multisindicato | empleador | tengo (registro en `/ingresar-empresa`) |
| Un usuario **desactivado** de cada rol | ¿sigue entrando? | falta: crearlos en la base local |
| Un trabajador de un sindicato **sin módulos** | ¿ve lo que no contrató? | falta: crearlo en la base local |

## Infraestructura

| Dato | Para qué | Dónde vive | Estado |
|---|---|---|---|
| API key de Render | leer configuración de servicios, variables, planes, health check | `.env` → `RENDER_API_KEY` (ya la usa el colector) | tengo |
| Token de Cloudflare | crear/verificar reglas del perímetro cuando exista | `.env` → `CLOUDFLARE_API_TOKEN` | falta: no hay cuenta todavía |
| `gh` autenticado | ramas, reglas de protección, secretos de Actions, colaboradores | `gh auth status` | tengo |
| Tokens de Grafana / Sentry | eje OBS: ¿se ve un ataque? | Render de Pruebas | tengo |
| Docker Desktop | herramientas que corren en contenedor (ZAP, si se usa) | a mano, avisar si no corre | tengo |
| Copia de la base en S3 | eje INF: ensayo de restauración, permisos del bucket | `.env` → `XSK_S3_BACKUP` (bucket/prefijo) + credenciales de solo lectura | falta: SDN dice que existe; hay que apuntarla |
| Proveedor de mail | R2 nivel 2 y R3 (confirmación de alta, recuperación de clave) | a elegir | falta: no existe |

## Herramientas de Code

Se instalan en la etapa 4, en `requirements-dev.txt` (jamás en
`requirements.txt`). Candidatas: `bandit`, `semgrep`, `pip-audit`,
`gitleaks` (binario), `sslyze`; `k6` ya está instalado; `httpx` ya es
dependencia de la app.

## Lo que XSK NO va a tocar sin preguntar

- Producción (no existe todavía; cuando exista, solo `configuracion`).
- Pruebas o Demo con tests `destructivo: si`: esos corren en local o en un servicio descartable (ver cabecera).
- Cuentas de personas reales, si alguna vez las hubiera en Pruebas.
