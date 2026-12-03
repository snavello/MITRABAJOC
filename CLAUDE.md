# CLAUDE.md — Mi Trabajo

Contexto del proyecto para Claude Code. Se lee al inicio de cada sesión.
Mantener este archivo actualizado cuando cambien decisiones o el estado.

**Este archivo se mantiene deliberadamente corto** — es lo que se carga
automático en CADA turno de CADA sesión, así que su tamaño es un costo fijo
de latencia. El detalle técnico completo de cada feature (por qué se hizo
así, bugs encontrados y su causa real, decisiones de UI puntuales) vive en
[`HISTORIAL.md`](HISTORIAL.md), que NO se carga automático — abrilo cuando
el trabajo puntual lo necesite. Al sumar una sección nueva acá: si es una
decisión/regla vigente, va en CLAUDE.md corto; si es la narrativa de cómo
se llegó a esa decisión, va en HISTORIAL.md.

## Qué es
App web para que trabajadores sindicalizados argentinos verifiquen si su recibo
de sueldo tiene bien calculados los aportes (jubilación, obra social, cuota
sindical, etc.) según el convenio de su sindicato. El trabajador sube foto/PDF del
recibo, una IA lo lee, y el sistema valida los aportes contra las fórmulas del
convenio. Es una **plataforma multi-sindicato**: la misma app sirve a varios
sindicatos, cada uno con su marca, conceptos y trabajadores, en aislamiento total.
Objetivo comercial: mostrarla a sindicatos y a un inversor como algo escalable.

## Stack y arquitectura
- **Repositorio:** `snavello/MITRABAJOC`
  (https://github.com/snavello/MITRABAJOC) es el ÚNICO repo del proyecto:
  todo se lee, se desarrolla y se pushea acá. Ese es el nombre canónico y
  con esas mayúsculas: escrito de otra forma GitHub redirige, el push anda
  igual e imprime un aviso de que el repositorio se movió -- que no es un
  error pero hace dudar cada vez. El repo
  viejo `snavello/MiTrabajo` es un PoC descartado, escrito en **Streamlit**:
  está abandonado, no se lee, no se toca y no se porta NADA de ahí. **Streamlit
  no se usa más en ningún caso** — si algo sugiere Streamlit, está mirando el
  repo equivocado.
- **Backend:** FastAPI + Jinja2.
- **Base de datos: Postgres, siempre.** `DATABASE_URL` es OBLIGATORIA y sin
  ella la app no arranca (db.py levanta un error explicando qué hacer). No
  hay fallback a SQLite: lo hubo hasta el 2026-09-11 y se sacó porque la
  suite entera validaba contra un motor que el proyecto no usa (detalle en
  "Afuera SQLite" de HISTORIAL.md). Producción y pruebas son Render
  gestionado; desarrollo local es el Postgres del `docker-compose.yml`.
- **Migraciones:** Alembic. El esquema lo administra Alembic, NO create_all:
  los cambios de modelo se aplican con `alembic upgrade head` sin borrar
  datos, y en Render corre solo en el Pre-Deploy. `db.crear_tablas()` quedó
  para un solo uso: que la suite arme el esquema de su base descartable.
- **IA:** API de Anthropic, tres usos con un modelo por defecto cada uno:
  `claude-sonnet-4-6` lee recibos y comprobantes (`extractor.py`),
  `claude-opus-5` responde las consultas sobre el convenio (`rag.py`) y
  `claude-sonnet-5` es el Asistente del Panel Sindical (`asistente.py`).
  **Esos tres son el DEFAULT, no algo fijo**: desde 2026-09-13 plataforma
  elige el modelo de cada uso en `/plataforma` → Uso de IA → Modelos. Se lee
  con `db.modelo_ia(uso)` en CADA llamada; vacío = la constante del módulo,
  que es donde sigue viviendo el default. `extractor.py` lo recibe por
  parámetro (es el único de los tres que no importa `db`, y conviene que siga
  así); `rag.py` y `asistente.py` lo leen ellos. Cada llamada de lectura de
  recibos queda registrada en `UsoIA` — ver "Costo de la IA".
- **Auth:** propia. Claves PBKDF2, sesiones como cookies firmadas HMAC (auth.py).
  Sesión por INACTIVIDAD, no por tiempo fijo desde el login: 15 minutos sin uso
  (`auth.IDLE_TIMEOUT_SEGUNDOS`). El middleware `renovar_sesion_por_actividad`
  (main.py) reemite la cookie en cada request autenticado; un usuario activo
  nunca se desloguea solo. **Auth propia; Google solo como identidad alternativa
  para cuentas YA registradas, nunca crea cuentas ni reemplaza la clave**
  (2026-11-06, decisión de SDN; `google_auth.py`, ver "Ingreso con Google" en
  HISTORIAL.md). Identifica contra CUALQUIER mail de la ficha de la cuenta
  (declarado, del padrón o de contacto); la verificación del mail la hace Google
  (`email_verified`); el mail tiene que ser de UNA sola cuenta entre todas las
  del rol. Alcance: trabajador, empresa y **panel del sindicato** (`/admin/google`,
  desde 2026-11-06). El operador tiene su mail en su CUENTA (`CuentaPanel.mail`,
  de la persona como la clave): lo cargan el alta de usuario (opcional, solo si la
  cuenta no tenía uno) o ella misma en «Tu cuenta»; también vale el
  `CuentaTrabajador.mail_padron` si está empadronada en alguno de SUS sindicatos.
  Nunca el mail de contacto ni el declarado sin confirmar del afiliado (los escribe
  quien se registre primero con ese CUIL). Una clave transitoria frena a Google.
  **Una persona, una identidad: el `sub` de Google y el mail confirmado valen para
  todos sus roles con el mismo CUIL** (2026-11-06): el panel también reconoce la
  cuenta de afiliado del mismo CUIL por su `google_sub` o su `mail_declarado`
  confirmado, **pero solo si esa cuenta prueba la identidad** (`nivel_origen` =
  `mail_padron`, `recibo_propio` o `presencial`, `db.SSO_ORIGENES_VALIDOS`): una
  cuenta de afiliado creada con el CUIL ajeno y un Gmail tipeado no abre el panel.
  Al entrar un afiliado así respaldado, se ata también su `CuentaPanel`.
  **Cookie separada por rol** (`COOKIES_POR_ROL` en main.py:
  `sesion_sindicato`/`sesion_plataforma`/`sesion_trabajador`/`sesion_empleador`)
  — cada rol lee y renueva SOLO su propia cookie, nunca una genérica
  compartida. Cualquier rol nuevo que se agregue tiene que sumar su cookie acá.
  Regla vigente por un bug real (dos pestañas con roles distintos se pisaban
  la sesión) — detalle completo en HISTORIAL.md, sección "Auth".
  **Excepciones sin manejar en un POST de página completa** (`/admin`,
  `/plataforma`) redirigen al login o al panel con un aviso, en vez de
  mostrar el JSON crudo de FastAPI — `sesion_vencida_o_denegada`/
  `error_no_manejado` en main.py, con `_es_navegacion_de_pagina`/`_panel_de`/
  `_rol_de` como helpers. Detalle en HISTORIAL.md.
- **Python 3.12** fijado con .python-version (3.12.8) + variable PYTHON_VERSION en
  Render. Python 3.14 rompe SQLModel ("Field 'id' requires a type annotation").
- **Deploy:** GitHub + Render, DOS servicios (desde 2026-09; el ciclo de una
  feature en una página está en [`FLUJO.md`](FLUJO.md), la infraestructura en
  `DESPLIEGUE_RENDER.md` y el porqué en `PLAN_ENTORNOS.md`):
  `mitrabajo-pruebas` sigue `main` (cada push redeploya), `mitrabajo-demo`
  sigue `demo` y solo cambia con `python promover_demo.py` (backup + merge +
  tag + push). Alembic corre solo en cada deploy (Pre-Deploy Command). Sobre
  `demo` nunca se programa.

## Archivos principales
- main.py — servidor y todas las rutas.
- db.py — modelos SQLModel, engine dual, acceso a datos, marca_sindicato().
  `CuentaTrabajador` es la PERSONA (una fila por CUIL, dueña de sus datos
  personales) y `Trabajador` el EMPADRONAMIENTO en un sindicato. Lo mismo en
  el panel: `CuentaPanel` es la clave del operador (por CUIL) y
  `UsuarioSindicato` su rol en cada sindicato.
- auth.py — hash de claves y sesiones.
- google_auth.py — ingreso con Google (OpenID Connect, código de autorización,
  urllib de la stdlib): URL de autorización, canje del código y `mail_verificado`
  (firma RS256 contra las claves públicas de Google + `iss`/`aud`/`exp`/
  `email_verified`/`nonce`; falla cerrado). Puro, no importa `db`. Google solo
  identifica: el mail verificado tiene que estar en la ficha de UNA sola cuenta
  registrada, en cualquiera de sus campos (`db.cuenta_para_google`); al entrar
  queda como declarado y confirmado (`db.entrar_con_google`). Alcance: trabajador,
  empresa y panel (`CuentaPanel.mail`, ver "Auth").
- extractor.py — lee recibos y comprobantes de aportes con IA.
- validador.py — motor de validación de fórmulas.
- semaforo.py — lógica del semáforo de aportes (ARCA).
- precios_ia.py — catálogo de precios de la API (`data/precios_ia.json`), el
  costo de cada llamada y los usos configurables (los tres de arriba, el
  Asistente de trámites, `grilla_salarial` y, desde 2026-11-27, `xsii`). Puro, no importa db.
- tu_dia.py — «Tu día», la franja de la portada del afiliado: rubros,
  configuración por sindicato (`Sindicato.tu_dia`), ítem del día
  determinista, **la trivia diaria** (`trivia_del_dia`: diez preguntas por
  día, barajadas por tanda sin repetir, determinista por fecha de Buenos
  Aires, así se renueva sola a la medianoche; `comentario_puntaje`) y
  cumpleaños. Puro; el contenido vive en `data/tu_dia/*.json` (cada ítem es
  un artículo: `titulo` + `parrafos` (3 o 4) + `url` https de la fuente; lo
  marcado `dudosa` no se muestra nunca). `tu_dia_fuentes.py` habla con
  MET Norway (clima) y el BCRA (dólar oficial), con caché en `CacheExterna`;
  `static/tu_dia.js` dibuja (la hoja con párrafos y enlace, la trivia con
  avance en `localStorage` por día). Ver "Estado actual" 39 y 46.
- geo.py — geocodificación de domicilios: Georef (provincia/localidad) +
  Nominatim (calle y altura). Ver "Georreferenciación" para las reglas.
- dashboard.py — agregados SQL del Panel Sindical (ver sección propia).
- esquema.py — indicadores de la **Sala de mando** (`/entornos/esquema`,
  `templates/esquema.html`): el esquema físico de toda la solución, vivo.
  Recibe la sesión, todo en SQL agrupado. Ver "Estado actual" 27.
- temas.py — los dos modelos de diseño (`laguna` por defecto, `noticiero`) y
  las paletas (`colm3na` / `sindicato`); resuelve el que ve una persona: el
  suyo, el de su sindicato o el por defecto. Puro. Ver PLAN_TEMAS.md.
- imagenes.py — achica toda imagen que se sube (`achicar(datos, perfil)`):
  webp, con alfa si lo tiene, sin agrandar, perfiles y topes por tipo. Puro, no
  importa `db`. `test_imagenes.py` clasifica con `ast` toda ruta con `UploadFile`.
- clave_inicial_plataforma.py — primera clave transitoria de un usuario de plataforma, desde la consola del servidor (ensayo / `--si --quien X`).
- achicar_imagenes.py — achica las imágenes YA guardadas (15 columnas de 12
  tablas) con el mismo `imagenes.achicar`: `diagnostico` / `aplicar` (ensayo) /
  `aplicar --si --quien X`. Ver `DESPLIEGUE_RENDER.md`.
- fechas.py — la hora de Buenos Aires, en un solo lugar. En el código de la
  app NO se llama a `datetime.now()` ni a `date.today()`: el servidor de
  Render corre en UTC y toda la app compara fechas como texto. Lo verifica
  `test_fechas.py` recorriendo los archivos con `ast`.
- formato_ar.py — los números en formato argentino (miles con punto, decimales
  con coma), puro; filtros de Jinja `miles`/`pesos`/`porcentaje`/`periodo_corto`/
  `cuil` y su espejo `static/numeros_ar.js` (un test compara que den lo mismo).
- cuit.py — el dígito verificador del CUIL/CUIT (módulo 11 de AFIP), ÚNICA
  implementación: `es_valido`, `normalizar`, `corregir`, `siguiente_libre`.
  Puro. `test_cuit.py` falla si otro .py escribe los pesos; `static/cuit.js`
  es la cortesía del navegador (sus pesos los compara `test_cuit_puertas.py`).
- regularizar_cuit.py — convierte los CUIL/CUIT inválidos cargados a mano (y
  los viejos de la demo, `identificadores_demo.py`) a un número válido en
  TODAS las tablas, en una transacción, con traza en `CambioIdentificador`.
  Su `INVENTARIO` es la lista de dónde vive un CUIL/CUIT; un test falla si
  aparece una columna nueva sin decidir. Uso en `DESPLIEGUE_RENDER.md`.
- encuestas.py — catálogo y reglas PURAS del módulo Encuestas (modos,
  cortes, tipos de pregunta, estados, disclaimer, textos de los avisos). No
  importa `db`, así que se prueba solo y rápido.
- resultados_encuesta.py — agregados SQL del dashboard de una encuesta. El
  umbral y los filtros se aplican acá, en la consulta, no en la pantalla.
- demo_encuestas.py — el padrón sintético y las tres tomas de encuesta de
  la demo (lo llama `cargar_demo.py`).
- cargar_encuesta_sintetica.py — llena de respuestas una encuesta YA
  publicada (no la crea: la arma una persona en el panel). Es la
  herramienta para preparar una demo sobre una encuesta de verdad. Sin
  `--si` no escribe nada. Ver "Llenar una encuesta con respuestas
  sintéticas" en DESPLIEGUE_RENDER.md.
- rag.py — piloto de consultas sobre el convenio: extracción de PDF,
  troceo, embeddings locales e indexación en segundo plano.
- listas.py — Listas del sindicato (`PLAN_LISTAS_VALIDACIONES.md`): las
  plantillas tipadas (grupo familiar, datos del afiliado, lista simple), el
  CSV modelo y el parseo con validación fila por fila. Puro, no importa
  `db`; el ensayo y la carga usan el mismo parseo. Ver "Listas del sindicato".
- validaciones_tramite.py — motor puro de validaciones de formularios de
  Trámites (fija + consistencia + `funcion`: listas, padrón y fórmulas con
  su propio evaluador `ast`; ver sección propia).
- recursos.py — Recursos de la landing `/entornos`: catálogo de la
  documentación del proyecto (los versionados en `recursos/` + los subidos
  a la base), el pase de 30 días que deja el PIN y la clasificación por tipo.
- docs/generador/ — generador de la documentación técnica
  (`recursos/documentacion-tecnica.html`): `extraer.py` lee el código con
  `ast` y deja `datos.json`; `generar.py` arma el HTML con los diagramas SVG
  de `diagramas.py` y los textos de `contenido.py`. Se corre a mano tras
  cambios grandes: `python docs/generador/extraer.py && python
  docs/generador/generar.py`.
- docs/integrador/ — **Documento integrador** (`recursos/colm3na-integrador.html`,
  «Colm3na, de punta a punta»): un HTML por capítulo en `partes/`, 77 capturas
  reales en `capturas/` (`manifest.json`, `LISTA.md`), `estilo.css` y
  `COMPONENTES.md` (cómo se escribe una parte). Se regenera a mano con
  `python docs/integrador/armar.py` (`--pdf` mide las páginas A4 y rehace la
  miniatura); conviene actualizarlo tras cambios grandes de funcionalidad.
- correo.py — el canal de mail (Resend, un POST con urllib, sin librería):
  códigos de registro y de recuperación de clave. `destino_valido` es la
  única puerta por la que sale una dirección; `pista()` la muestra tapada.
  Apagado sin `RESEND_API_KEY` + `MAIL_REMITENTE`.
- captcha.py — Cloudflare Turnstile (`verificar`, falla cerrado); parcial
  `templates/_captcha.html`. Apagado sin claves. Ver "Registro confirmado".
- push.py — notificaciones Web Push a la PWA del trabajador (novedades de
  trámites; apagado sin claves VAPID).
- xsk/ — **XSANDERS Security Kit** (plan en `PLAN_XSK.md`, método en
  `xsk/METODO.md`, skill `xsk`): `catalogo/` y `motor/` son genéricos (se
  extraen a repo propio cuando madure); `proyectos/mitrabajo/` es el
  registro de ESTE sistema (configuración, relevamiento, amenazas,
  hallazgos, corridas, avance). Todo Markdown con cabecera `clave: valor`,
  sin YAML ni tablas: versionado y portable. Lo sensible va en `.env`,
  nunca ahí. Ver "Estado actual" 26.
- xsd/ — **XSANDERS Design Kit** (skill `xsd`, se pide con «revisá el diseño
  con XSD» o `/xsd`): auditoría de diseño con revisores en paralelo, informe
  interactivo donde SDN decide cada hallazgo, aplicación con agentes y segunda
  vuelta. **El kit vive en su repo, `snavello/xsanders-design-kit`** (plugin
  de Claude Code); `.claude/skills/xsd/` es su copia textual fijada a un commit
  (`ORIGEN.md`, `test_xsd.py` compara los SHA-256): no se edita acá.
  `xsd/proyectos/mitrabajo/` es lo de Colm3na (ficha, inventario, sesiones,
  contexto, historial y las 113 fichas de estilo del catálogo). El kit trae
  además el **catálogo de 60 estilos** sobre ACME (`/xsd catalogo`). Los archivos de trabajo van en `xsd-trabajo/` (fuera
  de git). Ver `xsd/LEEME.md`.
- xsii/ — **XSII, Implementación inteligente** (Suite XSanders, `PLAN_XSII.md`
  X1–X20): `motor/` es genérico y PURO (tareas, estados calculados,
  confirmaciones, paso recomendado, qué frena y qué destraba; un test falla
  si importa algo de la app) y `proyectos/colm3na/` es el catálogo de las 34
  tareas de implementación de un sindicato, con un control por tarea que
  consulta la base (`controles.py`, firma `(s, sid)`, siempre por
  `sindicato_id`). `python -m xsii.informe "Sindicato"` imprime el tablero; la
  pantalla es `/entornos/xsii/{pid}` (`templates/xsii.html`, `static/xsii/`,
  vista en `xsii/proyectos/colm3na/vista.py`, contrato `docs/xsii/API.md`).
  Una tarea nueva es una entrada del catálogo más su control. Ver "Estado
  actual" 53.
- asistente.py — Asistente del Panel Sindical: pregunta en lenguaje
  natural → filtros del panel + resumen (ficha: `docs/ASISTENTE_PANEL.md`).
  `probar_asistente.py` + `medicion_asistente/` = set de aceptación del
  prompt contra la API real (gasta créditos; a mano, nunca en CI).
- asistente_tramites.py — Asistente de trámites (Herramientas de `/entornos`,
  `PLAN_ASISTENTE_TRAMITES.md`): el motor PURO que convierte las respuestas
  del onboarding en circuito por actor, formulario con la forma exacta del
  constructor, brechas, instrucción y JSON `colm3na.tramite` v1. `BRECHAS` es
  la lista cerrada de lo que Colm3na no hace; cuando algo se desarrolla, se
  saca de ahí. `asistente_tramites_ia.py` es la llamada a la IA (propone,
  nunca decide). Ver "Herramientas".
- laboratorio_modelos.py — **Laboratorio de modelos** (Herramientas de
  `/entornos`, `docs/LABORATORIO_MODELOS.md`): el banco de pruebas
  replicado, aislado de la app y abierto a otros proveedores por formato
  OpenAI (catálogo `data/laboratorio_modelos.json`: GPT de OpenAI, Kimi de
  Moonshot, Qwen de Alibaba; Anthropic sale de `precios_ia`). Mismo prompt del extractor;
  ensayos en `CasoHerramienta` sin identidad. Ninguna ruta de la app lo
  importa. Ver "Herramientas".
- implementacion.py — **Mesa de implementación** (`PLAN_IMPLEMENTACION.md`
  I1–I14, contrato `docs/implementacion/API.md`): el motor PURO de la
  ticketera equipo ↔ sindicato (seis tipos de tarjeta, estados y turnos,
  quién resuelve una aprobación, códigos PE0001 / AR000123 / HI0001, saneo
  de textos y topes). Modelos `Impl*` y funciones `impl_*` en db.py; rutas
  `/implementacion*` y `/api/implementacion/*` en main.py. Ver
  "Herramientas" y "Estado actual" 50.
- fiesta.py + mercadopago.py — **Fiesta SUPARA**, el subproducto de entradas
  de un evento masivo (`PLAN_FIESTA.md`, `docs/FIESTA.md`): `fiesta.py` es el
  motor puro (cupo, topes acumulados, vencimiento, ventana de la entrada,
  contenido del QR, CSV del padrón) y `mercadopago.py` el cobro por Checkout
  Pro sin SDK (preferencia, firma del webhook, consulta del pago, modo
  simulado). Modelos `Fiesta*` en db.py; rutas `/fiesta*` en main.py.
  Vive en Herramientas de `/entornos`; no es parte de Colm3na. Ver
  "Herramientas" y "Estado actual" 48. **Desde 2026-12-03 el mismo motor y
  las mismas tablas son además el módulo Eventos** (rutas `/admin/eventos*`,
  `/api/app/eventos*`, `/eventos*`; "Estado actual" 56).
- afiliacion.py + secretos.py + ticket_modelos.py — tres módulos puros (no
  importan `db`): `afiliacion.py` son las reglas de la afiliación, de la
  herramienta de prueba y del módulo **Afiliación en línea** (qué se pide,
  antigüedad del recibo, texto de aceptación, firma, saneo de lo que entra);
  `secretos.py` cifra con Fernet y la variable `SECRETOS_CLAVE` lo que
  plataforma guarda de un tercero (hoy, las credenciales de MercadoPago de
  cada sindicato); `ticket_modelos.py` es el catálogo de los 14 modelos de
  ticket de Eventos. Ver "Estado actual" 55 y 56.
- cargar_demo.py — carga 2 sindicatos de demo desde cero (sin AEFIP).
  **Carga la demo AL IMPORTARSE** (no tiene `if __name__`): nunca importarlo
  para leer una constante. Sus números viejos → nuevos, en `identificadores_demo.py`.
- cargar_marca_plataforma.py — siembra el logo y los colores de Colm3na
  (viven en la base, no en el código: sin esto un entorno nuevo arranca con
  el placeholder `static/logo_mitrabajo.svg`). Va primero al poblar.
- promover_demo.py / clonar_demo_a_pruebas.py / pg_cliente.py — operación de
  entornos: promover `main` a la demo, clonar los datos de demo a Pruebas
  (excepción, no rutina) y elegir un cliente de Postgres compatible con el
  servidor. Ver `FLUJO.md`.
- cargar_lote_sindicato.py — lote sintético completo para CUALQUIER sindicato
  existente (`--sindicato "AEFIP"`); `cargar_lote_uom.py` es la versión
  anterior, específica de la UOM. Ver "Lotes de datos sintéticos".
- cargar_bancaria.py — alta de "La Bancaria" con los conceptos del CCT 18/75
  (ver `docs/cct-1875-bancarios.md`) + su lote. `--rehacer-recibos` regenera
  solo los recibos del lote; `--borrar-recibos-de CUIL [--si]` borra los de
  una persona. Los montos salen de `grilla_bancaria.py` (puro, no importa `db`),
  que arma el recibo que corresponde para la Calculadora bancaria (ver
  "Herramientas"). **Las grillas viven en la base** (`GrillaSalarial`, una por
  convenio y mes; ver "Convenio y escalas"): los `data/grillas_bancarias/AAAA-MM.json`
  (hoy agosto 2026, transcripta del PDF firmado) son solo la SEMILLA, y la app
  le pasa las publicadas con `grilla_bancaria.registrar()`. `cargar_bancaria.py`,
  un script, sigue leyendo la semilla. `docs/recibos-bancaria-prueba/`
  tiene diez recibos PDF simulados del CUIL de prueba 27999999994.
- consulta_escalas.py — motor PURO de la consulta «Escala vigente» (opciones,
  selección, conceptos con etiqueta y evolución); `convenio_fichas.py` +
  `data/convenios/cct-18-75.json` — el CCT 18/75 en fichas (texto literal,
  situaciones, resúmenes `sin_revisar`); `escalas_fuente.py` (busca en
  labancaria.org), `escalas_lectura.py` (PDF escaneado → IA, dos veces),
  `escalas_controles.py` (los seis controles C1 a C6, puro) y `escalas_proceso.py`
  (la pasada, el hilo diario y la publicación). Los cuatro últimos son la
  actualización automática de la grilla; ver "Herramientas → Convenio y escalas".
- medir_dashboard.py — mide los endpoints del Panel Sindical con 50.000 recibos.
- e2e/ — robots de QA con Playwright (ver `e2e/README.md`).
- chequeo.py — autodiagnóstico de la instalación.
- mapa_funcional.py — **mapa funcional** de la plataforma: app → funcionalidad
  (las pestañas) → pantalla, rutas, código, tablas y servicios externos, con
  vista Lista y vista Grafo. Todo se lee del código con `ast` (rutas de
  main.py, llamadas entre funciones, clases `table=True` y el SQL escrito a
  mano, librerías y URLs de servicios); lo único a mano es `FUNCIONALIDADES`
  (qué prefijo de ruta es de qué funcionalidad) y los nombres legibles. Una
  ruta nueva que no encaje sale en "Sin clasificar": sumarle su regla.
  Revisado pieza por pieza el 2026-09-30: la ruta que arma la página entera
  de cada app va en su propia funcionalidad "(carga inicial)", las consultas
  de "¿está configurado?" no cuentan como llamar al servicio, las utilidades
  privadas de otro módulo no cuentan como usarlo, y las docstrings no son
  código. Las pantallas no se asignan a mano: una plantilla es pantalla
  de una funcionalidad si llama a sus rutas (fetch o action, en ella o en
  el JS que carga con <script src>). `test_mapa_funcional.py` verifica
  que nada de eso vuelva.
  **Orientación, nunca fuente de verdad**: no ve llamadas dinámicas; ante la
  duda manda el código. **Es herramienta del proyecto en `/entornos` →
  pestaña "Mapa funcional"** (`/entornos/mapa`, mismo pase y 404 en demo):
  el servidor lo arma del código DESPLEGADO una vez por proceso (2-3 s), **en un
  proceso hijo** (`mapa_funcional.armar_aparte`), y guarda solo el HTML comprimido
  (38 KB, no el grafo: eran +51 MiB retenidos); se renueva solo con cada deploy y a
  pedido con "Actualizar desde el código". Estética de la landing; vis-network va
  VENDOREADO en `static/vendor/vis-network/` (la CSP no deja cargar CDN).
  En la PC, `python mapa_funcional.py` escribe y abre
  `mapa-funcional/mapa.html` (no se versiona). El prompt para usarlo en
  otros proyectos es `docs/prompts/MAPA_FUNCIONAL.md`, publicado como
  Recurso con `python mapa_funcional.py --publicar-prompt`. Reemplazó a graphify
  (2026-09-30), que se probó y se desinstaló: por archivo o por función no
  servía y traía relaciones falsas. Detalle en
  `docs/chat/2026-09-30-mapa-funcional.md`.
- migrations/ — Alembic (env.py + versions/).
- alembic.ini — config de Alembic.
- templates/ — HTML de las 4 apps (trabajador, sindicato, plataforma,
  empresa: portada + panel de cada una, logins, selectores, verificación
  pública de credencial).
- static/ — 2 SVG base + marca.css (sistema de diseño compartido) +
  static/fonts/ (Barlow Condensed, licencia SIL OFL) + mapa.js (capa fina
  sobre Leaflet y las burbujas de los dos mapas de tablero, compartida por las
  cinco pantallas con mapa) +
  modales.js (arrastre de modales en escritorio y su movimiento, ver "Modales") +
  movimiento.css (las duraciones y curvas `--mov-*`/`--ease-*` de TODA la app,
  en un solo lugar, y cómo entran, se arman y se van los modales) +
  static/vendor/leaflet/ (Leaflet 1.9.4 vendoreado, jamás CDN) +
  static/vendor/preact/ (Preact 10.29.8 + htm 3.1.1, solo para la v2 del
  Panel Sindical; `ORIGEN.md` guarda el SHA-256 de cada archivo y un test lo
  compara) + static/panel_v2/ (los módulos de la v2, ver Pendientes 11).
- data/seed_aefip.json — semilla histórica; ya NO se carga por defecto.
- data/precios_ia.json — precios de la API de Anthropic (USD por millón de
  tokens), con su fuente y su fecha de lectura. A mano, no hay scraper.
- data/topes_ss.csv — vigencias de topes de la seguridad social (ver
  "Topes de base imponible" en HISTORIAL.md).
- .claude/skills/diseno-mi-trabajo/ — skill con las reglas del sistema de diseño
  (incluido "Movimiento": tokens de duración y curva, caso cero en la v2 del Panel);
  .claude/skills/frontend-design/ — skill oficial de Anthropic para dirección visual general;
  .claude/skills/emil-design-eng/ — skill de Emil Kowalski sobre animación y pulido de
  interfaz, copia textual fijada a un commit (`ORIGEN.md`): es referencia, y ante un
  choque manda `diseno-mi-trabajo`;
  .claude/skills/impeccable/ (+ `.claude/agents/impeccable-*.md`) — skill
  **Impeccable** de Paul Bakaus (impeccable.style, Apache 2.0, instalada el
  2026-10-19 para la revisión de diseño pantalla por pantalla): 24 comandos
  (`/impeccable critique|audit|polish|typeset|layout|colorize|animate|
  clarify|distill|quieter ...`), copia textual fijada a un commit
  (`ORIGEN.md`, con qué NO se instaló: ni los hooks del detector, que
  necesitan un binario bajado, ni el modo `live`, que pide abrir la CSP).
  Mismo orden: ante un choque manda `diseno-mi-trabajo` (su `craft-floor`
  prohíbe el kicker y los números de sección, que acá se quedan), y los
  colores son SIEMPRE los cuatro de marca del sindicato. **La revisión de
  diseño arrancó el 2026-10-19** con el constructor de Trámites (dirección
  A, "hoja de trabajo"), la tira de pestañas de los dos paneles (pastillas
  de texto, activa en blanco) y las pantallas de Noticias, Beneficios y
  Notificaciones con la misma hoja (las clases `.ct-layout/.ct-riel/
  .ct-area/.ct-pasog/.ct-guardar/.ct-ancho` son el patrón para cualquier
  pantalla de alta del panel); los mockups viven en el lienzo
  https://claude.ai/artifact/39fiNwNrpcyDXpGaQHqNnn.
- **FLUJO.md** — el ciclo de un cambio en una página: de tu PC a Pruebas y de
  Pruebas a la demo, con los comandos y las tres reglas.
- **HISTORIAL.md** — changelog técnico detallado, no se carga automático.

## Los cuatro roles
1. Admin de plataforma — /plataforma con CUIT + PLATAFORMA_PASSWORD. Da de alta
   sindicatos (con marca y logo) y **al primer administrador de cada uno**. Login → `/plataforma/inicio`
   (portada de tarjetas) → `/plataforma` (panel de siempre).
2. Usuario de sindicato — /admin con CUIT + clave (una sola clave aunque
   trabaje en varios sindicatos: elige a cuál después del login). Gestiona conceptos, fórmulas,
   trabajadores, empleadores y reportes SOLO de su sindicato (aislamiento
   total). Login → `/admin/inicio` (portada) → `/admin` (panel con 14
   entradas en una tira de pestañas deslizable: Panel Sindical, Reportes,
   Reglas, Conceptos, Trabajadores, Aprendizaje, Noticias,
   Beneficios, Notificaciones, Trámites, Empleadores, Convenio, Seccionales
   y Áreas y Usuarios; varias dependen de un módulo; con `afiliacion_online`
   y `eventos` se suman «Afiliaciones» y «Eventos»). Desde el sprint de
   Áreas V2 no es un rol sino **tres** (ver "Áreas, permisos y ruteo"):
   Super Admin (= Admin de Sede Central, el de siempre, ve las 14),
   Admin de Seccional (lo mismo pero solo sobre SU seccional) y usuario de
   área (solo las secciones que le dé su área, y solo sobre su alcance).
   **Quién da de alta a quién y cómo nace la clave**: ver "Alta de
   administradores y clave inicial" (abajo de los cuatro roles).
3. Trabajador — /ingresar con CUIL + clave. Identidad única (un CUIL para toda la
   plataforma). Empadronamiento por sindicato: si el CUIL está en varios, elige;
   la app se pinta con la marca del elegido. Login/elección → `/app/inicio`
   (portada) → `/app` ("Tu Recibo", 6 pestañas: Tu Recibo, Credencial,
   Novedades, Mis Aportes/semáforo, Capacitación, Trámites; con el módulo
   `grilla_convenio`, además «Grilla salarial y convenio»; con `eventos`,
   «Eventos»; y quien el sindicato marcó como delegado, con
   `afiliacion_online`, «Afiliar»).
4. Empresa (empleador) — /ingresar-empresa con CUIT + clave (autorregistro).
   Identidad única por CUIT, puede estar dado de alta en varios sindicatos
   (mismo criterio que pluriempleo). Login/elección → `/empresa/inicio`
   (portada) → `/empresa` (2 pestañas: Notificaciones, Trámites). Solo existe
   si el sindicato tiene el módulo `"empleadores"` habilitado — ver
   "Empleadores" en HISTORIAL.md.

## Alta de administradores y clave inicial
Una sola regla, sin excepciones (2026-11-06, pedido de SDN: «dónde se dan de
alta los administradores y cómo ingresa la clave»):

| Quién entra | Quién lo da de alta | Dónde | Qué escribe quien da el alta |
|---|---|---|---|
| **Primer administrador (Super Admin) de un sindicato** | el admin de **plataforma** | `/plataforma` → «Crear un administrador de sindicato» (`POST /plataforma/usuario`) | CUIL, nombre y una **clave inicial** |
| **Cualquier otro usuario del sindicato** (otro Super Admin, Admin de Seccional, usuario de área) | el **Super Admin del sindicato** (un Admin de Seccional da de alta usuarios de SU seccional, nunca Super Admins) | `/admin` → «Áreas y Usuarios» → Usuarios (`POST /admin/usuario`) | CUIL, nombre, rol y una **clave inicial** (no se pide si la persona ya tiene clave del panel por otro sindicato: entra con la de siempre) |
| **Usuario de plataforma** (otro rol, otra tabla) | un superadmin de plataforma | `/plataforma/usuarios` | usuario y **clave transitoria** (vence a los 7 días) |

- **Mail opcional del administrador** (para entrar con Google, 2026-11-06): el
  alta de usuario (`POST /admin/usuario`, también al editar) y la de plataforma
  (`POST /plataforma/usuario`) tienen «Mail (opcional)». Va a la CUENTA de la
  persona (`CuentaPanel.mail`) **solo si todavía no tenía uno**: un sindicato no le
  cambia el mail con que entra al panel de otro. La persona lo carga o cambia en
  «Tu cuenta» → «Tu mail» (`POST /admin/cuenta/mail`, pide la clave actual).
- **La clave inicial es transitoria**: la escribe quien da el alta, y **se la
  pasa a la persona por fuera de la app** (en mano o por un canal de
  confianza; la app no manda mails con claves). Nunca es la clave definitiva.
- **Primer ingreso al panel** (`POST /admin/login`): con la clave transitoria
  la clave es correcta pero **no se abre la sesión**. La app lleva a «Elegí tu
  clave» (`/admin/cambiar-clave`, token firmado de 10 minutos): clave
  transitoria + clave nueva (mínimo 8 caracteres, distinta de la transitoria)
  + repetirla. Recién ahí se abre la sesión (o el selector de sindicato, si
  trabaja en varios). Si el token vence, vuelve a ingresar con la transitoria.
- **Dónde vive la bandera**: `CuentaPanel.debe_cambiar_clave` (la clave es una
  por persona, su estado también). `UsuarioSindicato.debe_cambiar_clave` se
  deja como estaba: es solo la puerta de entrada de un alta
  (`_mover_clave_a_la_cuenta` la copia a la cuenta y la fila no la vuelve a
  leer). Sin migración: la columna de la cuenta ya existía desde 2026-10-17.
- **Después del primer ingreso**:
  - **Cambiar la propia clave**: «Tu cuenta» (portada del panel) → «Cambiar
    mi clave» (`POST /admin/cuenta/clave`): clave actual + nueva + repetir.
    Lo puede hacer cualquier operador, sea cual sea su rol.
  - **Olvidó la clave**: el **Super Admin de su sindicato** usa «Restablecer
    clave» en la fila del usuario (`POST /admin/usuario/restablecer-clave`):
    genera una clave transitoria al azar, la muestra **una sola vez** y el
    próximo ingreso vuelve a pasar por «Elegí tu clave». Reglas de
    aislamiento: solo el Super Admin (nunca un Admin de Seccional), solo a un
    usuario activo de SU sindicato, nunca a sí mismo (para eso está «Cambiar
    mi clave»), y **nunca a quien también trabaja en otro sindicato**, porque
    la clave es una sola y abre el otro panel: ese caso lo resuelve plataforma.
  - **Plataforma** puede resetear la clave de cualquier operador
    (`POST /plataforma/reset-clave`, tipo sindicato): lo que escribe también
    es transitorio y obliga a elegir una propia. Es la salida para el único
    Super Admin que perdió su clave y para quien trabaja en varios sindicatos.
- **Qué NO hay** (decisión abierta, a confirmar por SDN): la clave transitoria
  del panel **no vence** (la de plataforma sí, 7 días) y la que escribe quien da
  el alta no tiene largo mínimo (la que elige la persona sí: 8).

## Variables de entorno (Render)
- DATABASE_URL — Internal Database URL del Postgres de Render. Si está, usa Postgres.
- ENTORNO — `local`/`pruebas`/`demo`/`prod` (`entorno.py`). En `local` y
  `pruebas` la app muestra un distintivo fijo con entorno + versión (para
  no confundir pantallas en una presentación); en `demo`/`prod` y sin la
  variable, nada. Va también en el "Acerca de". Donde hay distintivo existe
  además `/entornos`: landing interna con los 8 accesos (4 logins x
  Pruebas/Demo, hosts en `entorno.URLS`) y la versión que corre en cada
  uno, que lee de `/api/version` (público, en todos los entornos). Debajo,
  **Recursos** (`recursos.py`): la documentación del proyecto catalogada
  con miniatura, descripción y fecha -- los versionados en `recursos/`
  (`recursos.SEMILLA`) más los subidos desde la misma landing (tabla
  `Recurso`, bytes en la base). **Toda la landing está detrás de un PIN**
  de ocho dígitos (`PIN_ENTORNOS`, abajo) que se ingresa una vez por
  dispositivo y deja un pase de 30 días (cookie `pase_entornos`, NO es una
  sesión de rol); una sesión de plataforma vigente también entra. Un enlace directo a
  `/recursos/.../archivo` sin pase cae en la puerta y, con el PIN, abre ese
  documento (`?siguiente=`, solo paths `/recursos/`). Detalle en
  HISTORIAL.md, "Recursos en la landing" y "PIN de la landing".
- URL_PUBLICA / HOSTS_PERMITIDOS / REENVIO_HOST_ANTERIOR — el origen público del
  entorno (`entorno.url_publica()`; sin la variable, el de `entorno.URLS`: el
  dominio propio), los hosts extra que la app acepta, y el reenvío: un pedido que
  llega por la dirección de Render del servicio (`entorno.HOSTS_ANTERIORES`) recibe
  un 308 a la misma ruta en el origen público (`entorno.reenvio_de_host`; `0` lo
  apaga). `/healthz` y `/readyz` quedan fuera de las dos cosas.
- PIN_ENTORNOS — PIN de ocho dígitos de la landing `/entornos` (`entorno.py`,
  default `09211999`). Cinco intentos fallidos seguidos desde una IP hacen
  esperar un minuto. Cambiarlo en Render no desloguea a nadie: los pases ya
  emitidos siguen valiendo hasta sus 30 días (van firmados con SESSION_SECRET;
  para cortarlos, cambiar ese secreto).
- ANTHROPIC_API_KEY — clave de la API de Anthropic.
- PLATAFORMA_CUIT — CUIT del login de plataforma (default 20000000000).
- PLATAFORMA_PASSWORD — clave del login de plataforma.
- SESSION_SECRET — secreto para firmar cookies de sesión.
- PYTHON_VERSION — 3.12.8 (redundante con .python-version, a propósito).
- DEMO_DATABASE_URL — solo en el `.env` de la PC de quien promueve: External
  Database URL de la base de demo, para el `pg_dump` de `promover_demo.py`.
- GRAFANA_URL / GRAFANA_TOKEN_LECTURA (Viewer) / GRAFANA_TOKEN_CONFIG (Editor) —
  solo Pruebas: la pestaña Observabilidad de `/entornos` (ver "Estado actual" 25).
  GRAFANA_METRICS_TOKEN (solo `metrics:write`) para el hilo colector de métricas;
  COLECTOR_METRICAS=off lo apaga.
  SENTRY_URL opcional. Detalle y vencimiento en `DESPLIEGUE_RENDER.md`.
- TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID — avisos al teléfono del equipo
  (`telegram.py`, solo Pruebas por ahora): errores no previstos al instante,
  resumen del día a la hora de TELEGRAM_RESUMEN_HORA (21:00 BA por defecto,
  `resumen_diario.py`) y las alertas de Grafana por su propio punto de
  contacto. Sin las dos, apagado en silencio. Ver "Estado actual" 25.
- OPENAI_API_KEY / MOONSHOT_API_KEY / DASHSCOPE_API_KEY (+ `*_BASE_URL`
  opcionales) — claves de OpenAI (GPT), Moonshot (Kimi) y Alibaba (Qwen)
  SOLO para el Laboratorio de modelos de `/entornos`; ninguna ruta de la
  app las usa. Sin ellas, esos modelos se ven pero no se eligen (también se
  pegan desde la misma pantalla).
- DIDIT_API_KEY — clave de Didit (verificación de identidad: documento, prueba de
  vida, cara y RENAPER): la usan las herramientas «Verificación de identidad» y
  «Afiliación en línea, prueba» de `/entornos` y, desde 2026-12-03, el módulo
  **Afiliación en línea** (sin ella el delegado no puede generar el QR y su
  pestaña dice por qué). Las claves `sk_test_` son
  sandbox (todo simulado). `IDENTIDAD_TOPE_INTENTOS` (5 por persona y hora) y
  `DIDIT_GUARDAR_SESION=1` (Didit conserva la sesión; por defecto no). Sin la
  clave, apagada en silencio.
- VAPID_PRIVATE_KEY / VAPID_PUBLIC_KEY / VAPID_CLAIM_EMAIL — Web Push de la
  PWA (push.py); sin las tres, el canal queda apagado en silencio.
- RESEND_API_KEY / MAIL_REMITENTE — canal de mail del registro y la
  recuperación de clave (`correo.py`); sin las dos, apagado en silencio y el
  registro cae a nivel 1. TURNSTILE_SITE_KEY / TURNSTILE_SECRET — captcha de
  los registros y la recuperación (`captcha.py`); sin las dos, apagado.
  Detalle y prerrequisitos (Cloudflare, Resend) en `DESPLIEGUE_RENDER.md`.
- LECTURA_CUPO / LECTURA_ESPERA_S — lecturas de documentos (foto o PDF) que pueden
  procesarse a la vez en un proceso (default 2) y cuántos segundos espera un pedido
  su turno antes de contestar 503 (default 45). Cada lectura pica ~30 MiB.
- MP_ACCESS_TOKEN / MP_WEBHOOK_SECRET / MP_MOCK — MercadoPago de la **Fiesta
  SUPARA** (`mercadopago.py`), con las credenciales de la aplicación de
  Checkout Pro del sindicato (para la prueba, la de SDN). `MP_MOCK=1` simula
  el pago sin salir (checkout propio en `/fiesta/mp-simulado/{id}`); sin
  token ni mock, el cobro está apagado y reservar da E-FIESTA-05. El webhook
  falla cerrado sin `MP_WEBHOOK_SECRET`. Paso a paso en `docs/FIESTA.md`.
  **En el módulo Eventos las credenciales no son variables**: son por
  sindicato, las carga plataforma y viven cifradas en la base. `MP_MOCK=1`
  simula el cobro en los dos y **no vale con `ENTORNO=prod`**.
- SECRETOS_CLAVE — clave Fernet con que se cifra lo que plataforma guarda de
  un tercero (`secretos.py`; hoy las credenciales de MercadoPago de cada
  sindicato, módulo Eventos). Se genera una por entorno
  (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`).
  Sin ella no se pueden guardar credenciales (503 `E-EVENTO-02`) y el cobro
  queda apagado; los eventos gratuitos andan igual. **Si se pierde o se
  cambia, lo guardado queda ilegible y hay que volver a cargarlo.** Pasos en
  `DESPLIEGUE_RENDER.md`.
- INTEGRADOR_PIN — PIN del **link directo al Documento integrador**
  (`/documento-integrador`, 2026-11-13): para quien recibe el documento y no
  tiene usuario. El pase (cookie `pase_integrador`, 7 días, firmado y atado al
  PIN vigente) abre SOLO ese documento; cambiar el PIN corta los pases. Freno
  por IP propio. Sin la variable, la ruta da 404. Test:
  `test_documento_integrador.py`.
- GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET — cliente OAuth de Google Cloud para
  «Continuar con Google» en `/ingresar`, `/ingresar-empresa` y `/admin` (`google_auth.py`);
  sin las dos, apagado: el botón no se dibuja y las rutas dan 404. Lleva una
  sola URL de retorno por entorno (`/ingresar/google/callback`). Pasos en
  `DESPLIEGUE_RENDER.md`.
- ESCALAS_AUTO / ESCALAS_HORAS — el proceso diario que actualiza la grilla
  salarial (`escalas_proceso.py`, ver «Convenio y escalas»). `ESCALAS_AUTO=1`
  prende el hilo y SOLO corre en el entorno `pruebas`; sin la variable, apagado
  (el botón «Buscar ahora» de la vista de estado anda igual). `ESCALAS_HORAS`
  son las pasadas, hora de Buenos Aires (default `10:00,16:00`). Para leer
  necesita `ANTHROPIC_API_KEY` y `MOCK_EXTRACTOR` distinto de 1; los avisos
  salen por Telegram si está configurado.

## Accesos de la demo
- Plataforma: CUIT 20000000000 + PLATAFORMA_PASSWORD.
- Admin UOM: CUIT 20111111120 / uom-demo (Super Admin).
- Admin Gastronómica: CUIT 20222222223 / fega-demo (Super Admin).
- UOM, Admin de Seccional de Rosario: 20555555556 / rosario-demo.
- UOM, un usuario por área (la lista completa la imprime `cargar_demo.py`
  al terminar). Los dos que muestran el contraste de un vistazo:
  27777777772 / prensa-demo (Prensa de Sede Central, alcanza a todo el
  país) y 20888888889 / prensacba-demo (el mismo perfil, recortado a
  Córdoba). El de Prensa central, además, NO está en el padrón a propósito:
  trabaja en el gremio sin estar afiliado.
- Trabajador un solo sindicato: CUIL 20111111112 (UOM).
- Trabajador pluriempleo (ambos): CUIL 27222222228.
- Empresa un solo sindicato: CUIT 30999888778 (UOM) — registrarse en `/ingresar-empresa`.
- Empresa multisindicato (ambos): CUIT 30111222335.
- Admin La Bancaria: CUIT 20333444551 / bancaria-demo (sindicato con lote
  sintético completo, recibos según CCT 18/75 — ver `cargar_bancaria.py`).
- **Usuarios de prueba que se CONSERVAN en Pruebas** (La Bancaria, seccional
  Lomas de Zamora, pedido de SDN 2026-10-17; no son de nadie): 23010101018 /
  23010 (Admin de Seccional, el que destapó el bloque 7 del alcance),
  20900000015 / diag-code-2026 (Admin de Seccional) y 20900000023 /
  diag-code-2026 (usuario de área Secretaría General). Sirven para repetir
  cualquier verificación del alcance sin crear nada.
- **Recargados el 2026-10-23 en Demo y Pruebas** (`cargar_demo.py` + el lote de
  la UOM): todos los accesos de arriba entran en los dos entornos, verificado
  por HTTP. La UOM quedó con id 8 y la Gastronómica es "Federación
  Gastronómica" (id 9). Trabajador del lote de la UOM: CUIL 27730000000 /
  clave 27730 (los demás, del bloque 7300000x).
- Todos estos números cumplen el módulo 11 desde 2026-10-10 (PLAN_CUIT_MOD11.md,
  etapa 3). Los de antes (`20111111110`, `20111111119`...) ya no sirven en una
  base cargada de cero; el mapa viejo → nuevo es `identificadores_demo.py`.

## Decisiones tomadas (no rediscutir sin motivo)
- **Motor: Render Postgres** (no Supabase). La app ya tiene auth propia, que es el
  mayor valor de Supabase; el Storage se resolvió guardando logos en la base.
- **Datos desde cero:** la demo arranca limpia, sin AEFIP. En producción los
  sindicatos se dan de alta desde el panel de plataforma.
- **Logos en la base:** columnas logo_datos (bytes) + logo_mime en Sindicato;
  se sirven por /logo/{id}, con `?v={logo_v}` (largo en bytes) como sello de
  versión para romper cache al editar. Mismo patrón para firma del sindicato,
  foto de perfil de trabajador/empleador, imágenes de noticias/beneficios,
  archivos adjuntos de notificaciones/trámites — todo bytes en la base, nunca
  disco (no hay disco persistente en Render).
- **Todo lo que sale de `/static/` va con sello `?v=`, sin excepción.** Esa
  ruta se sirve con `Cache-Control: public, max-age=3600`: sin sello, un
  cambio tarda hasta una hora en llegarle a quien ya visitó la app, y
  mientras tanto ve el HTML NUEVO con el archivo VIEJO — peor que ver la
  versión anterior entera. `marca.css` quedó sin sello y así se rompió el
  modal de noticias en producción (2026-09-03). El sello lo da
  `main._sello_static(nombre)` (global de Jinja, mtime+tamaño del archivo, no
  `version.py`: cambia aunque nadie suba la versión). Un archivo nuevo en
  `/static/` que una plantilla referencie tiene que usarlo.
- **JSON como JSONB:** las columnas JSON del proyecto usan `db.JSON_TIPO`
  (`JSON().with_variant(JSONB, "postgresql")`), que es la misma expresión que
  usan las migraciones. **Una columna JSON nueva va con `JSON_TIPO`, no con
  `JSON` pelado**: si no, el modelo dice `json` donde la migración crea
  `jsonb` y la suite pasa a probar contra un tipo que no es el que corre.
  **No queda ninguna columna en `json`**: las siete históricas (alias de
  Concepto, los tres `detalle`, `fragmentos_usados`, `parametros`, `resumen`)
  se convirtieron en la migración `d2c8f04a6b31`. Medido antes de hacerlo
  sobre una copia de la demo con 15.000 recibos: 1,5 s las siete juntas. El
  `ALTER COLUMN ... TYPE` reescribe la tabla con lock ACCESS EXCLUSIVE, así
  que a esta escala son segundos de espera en el Pre-Deploy; si estas tablas
  llegaran a millones de filas hay que repensarlo (columna nueva, backfill
  por lotes y swap).
  **`test_migraciones.py` compara los dos esquemas** — tablas, columnas, tipos
  y obligatoriedad — levantando uno con `create_all` y otro con `alembic
  upgrade head`. Existía como promesa en `conftest.py` desde que la suite pasó
  a Postgres y se escribió recién el 2026-09-12, cuando encontró 15 columnas
  `json`/`jsonb` desalineadas y 8 que el modelo dejaba nulas y la base no.
- **Aislamiento entre sindicatos: total.** Marca por sindicato: 4 colores
  (`color_base`, `color_primario`, `color_acento`, `color_secundario`), inyectados
  como `--marca-base/primario/acento/apoyo` en cada plantilla. `color_base` es el
  único validado como oscuro (`_es_oscuro()` en main.py, umbral de luminancia
  percibida < 140/255) — es el fondo de la portada del trabajador y de todos los
  encabezados oscuros; si no es oscuro, el alta/edición de sindicato se rechaza.
  El semáforo NUNCA toma la marca (colores fijos de estado: verde=pagado,
  amarillo=parcial, rojo=impago). Mismo criterio de aislamiento total se
  extendió a Empleadores (ver HISTORIAL.md).
- **Semáforo ARCA:** el trabajador va a ARCA con un botón, resuelve el captcha él
  mismo y sube la captura/PDF; la IA la lee. NO se automatiza el captcha (frágil y
  zona gris legal). ARCA cubre jubilación y obra social, NO ART. Estados:
  pagado/parcial/impago/no_presentada/no_declarado/informado (ver
  "Ajustes de recibos, aportes y trámites" en HISTORIAL.md para "INFORMADO").
- **Un solo encabezado para las cuatro apps, de UNA línea** (2026-09-13,
  reducido a una línea el 2026-09-23): ninguna plantilla escribe el suyo, se
  arma con `{% include "_encabezado.html" %}` (+ `static/encabezado.css`, que
  el propio parcial carga porque `trabajador.html` y `empresa.html` no cargan
  `marca.css`). Es una sola barra oscura: **logo del sindicato a la izquierda
  y Colm3na a la derecha**, el logo del gremio a 62px de alto y ancho libre
  (46 en móvil) contra los 24 de Colm3na (19 en móvil) -- el gremio manda y
  Colm3na firma. **No hay cinta** (era una franja entera para decir el rol
  del panel) y **el nombre de la pantalla no se escribe en ninguna app**: la
  tira de pestañas, o la barra de abajo en el afiliado, ya dice dónde estás.
  El nombre del sindicato en texto solo si no hay logo. Donde la marca
  principal ES la plataforma, el logo grande de la izquierda es el de Colm3na
  y a la derecha no se repite. `enc_rol` y `enc_pantalla` ya no existen; las
  variables que quedan son `enc_volver`, `enc_fecha`, `enc_fija` y
  `enc_plataforma`. Fuera del sistema a propósito: los 3 logins standalone
  (logo de plataforma grande, 148/85px) y las herramientas internas
  (`/entornos`, informes de carga). Reglas completas en la skill
  `diseno-mi-trabajo`; el porqué, en HISTORIAL.md.
- **Las pantallas interiores claras van sobre una "mesa", no sobre un plano
  liso** (2026-09-24, `static/interior.css` + `templates/_fondo_interior.html`).
  Tres capas, ninguna toca el contenido: la **mesa** (gris frío), la
  **textura** fija (retícula de colmena al 6% de alfa en el trazo + dos halos
  difuminados del acento y el primario DEL SINDICATO) y la **franja** de
  marca, que baja del encabezado y se desvanece en la mesa. El contenedor de
  ancho máximo que cada pantalla ya tenía (`.cont`, `.wrap`, `main`,
  `.hilo`, `.cuerpo`) lleva `mesa-cont`, que solo lo levanta por encima.
  **La franja es opt-in** (`<body class="mesa franja">`) y hoy la usan las
  ocho. Lo que queda ARRIBA de todo sobre ella tiene que separarse por LUZ y
  no por contraste de color: la tarjeta oscura del recibo lleva filo de 1px
  y brillo interior (`.rc-panel` en trabajador.html), y en la app de empresa
  el título y su bajada van en claro. Una pantalla nueva que ponga algo
  oscuro o un texto en tinta arriba de todo tiene que resolver lo mismo.
  **En teléfono se apaga todo**
  (≤760px). Una pantalla se suma con el include, `mesa` (y `franja` si
  corresponde) en el `<body>` y `mesa-cont` en su contenedor. **No va** en
  los logins, el primer ingreso de plataforma, las cuatro portadas (que
  tienen su propio ambiente, "Portadas v2" en marca.css) ni las pantallas
  que ya son oscuras.
- **El título de cada pantalla se escribe igual en las tres apps**
  (2026-09-24): condensada, 31px, mayúsculas -- el tratamiento que ya tenía
  `.rc-h1` ("SUBÍ TU RECIBO") y que ahora usan todas. Antes cada app iba por
  su lado: 26px en system-ui en el afiliado, 22px condensada en los dos
  paneles. Lo lleva la clase **`titulo-pagina`**, y solo el PRIMER título de
  cada panel y de cada sub-panel: los encabezados de sección que vienen más
  abajo ("Noticias cargadas (30)") siguen chicos y en tinta. Va en **blanco**
  arriba de 760px, porque ahí atrás baja la franja de marca, junto con la
  bajada pegada al título (menos lo que traiga superficie propia, como un
  `<code>`); en teléfono no hay franja y vuelve a la tinta. Una pantalla
  nueva marca su título con esa clase y no define tipografía propia.
- **La pestaña "Fórmulas" se llama Reglas** (2026-09-24) y su título es
  "Reglas de control". Solo cambió lo que lee una persona: la clave de la
  sección sigue siendo `formulas` en `permisos.py`, la ruta sigue siendo
  `/admin/formula` y el ancla `#formulas` -- renombrar la clave obligaría a
  migrar los permisos ya asignados de cada área.
- **La plataforma se llama Colm3na, no "Mi Trabajo"** (2026-09-13): el
  nombre viejo salió de todo lo que ve una persona — títulos del navegador,
  banda MRZ de los tres ingresos, `alt` de los logos, textos del panel de
  plataforma, verificación pública de credencial y el título por defecto de
  una notificación push. El manifest de la PWA ya decía Colm3na. Patrón de
  los `<title>`: **`<pantalla> — {{ sindicato }}`** donde hay sindicato
  (manda el gremio, igual que en el encabezado) y **`Colm3na — <pantalla>`**
  donde no lo hay (ingresos, plataforma, verificación). Queda "Mi Trabajo"
  solo en documentación interna y comentarios de código.
- **Toda imagen se achica en el servidor al subirla** (2026-11-05, SDN,
  `imagenes.py`): lado mayor por perfil -- `logo` 512 px (admite SVG de hasta
  200 KB), `firma` 800, `perfil` 512 (afiliado y empresa), `publicacion` 1.600
  (noticias y beneficios), `adjunto` 1.600 (imágenes de notificaciones y
  trámites; PDF y Word pasan tal cual). Siempre webp (con alfa si la original
  lo tiene), nunca agranda, tope de entrada 8 MB **y de 40 millones de píxeles,
  mirado ANTES de decodificar** (un PNG liso de 11.000x11.000 pesa 117 KB y ocupa
  606 MB: una bomba para el web de 512 MB), y un GIF animado queda fijo (primer
  cuadro). Un SVG con `<script`, `on*=` o `javascript:` se rechaza. Una imagen
  inválida da 400 / aviso en pantalla, nunca 500. Lo ya guardado se achica con
  `achicar_imagenes.py` (ensayo y `--si`, `DESPLIEGUE_RENDER.md`).
  Quedan afuera a propósito los documentos para la IA, el contrato, el
  convenio, Recursos y `fotos_tema` (incluidas las fotos propias del sindicato). Una puerta nueva de imagen pasa por
  `imagenes.achicar` (lo exige `test_imagenes.py`). **Los formatos que se abren
  son cuatro, JPEG, PNG, WEBP y GIF** (`imagenes.FORMATOS_PERMITIDOS`), y todo
  `Image.open` sobre bytes de una persona pasa por `imagenes.abrir_imagen` o lleva
  `formats=`: lo exige `test_formatos_imagen.py`, que recorre el código con `ast`.
  Un JPEG sin pérdida o de otra variante poco común se rechaza mirando los
  marcadores, antes de decodificar; TIFF, BMP, ICO y el resto dan el mismo error
  que un archivo que no es imagen.
- **Una foto que lee la IA se decodifica UNA vez, ya reducida a 2.000 px** (2026-11-06,
  OOM de Pruebas con una foto de celular: ~150 MiB de pico sobre un servicio de 512 MiB
  que reposaba en 356). `lectores.abrir_imagen` (JPEG con `draft`, EXIF en el lugar) es la
  única puerta; OCR, tapado y lo que viaja a la IA usan esa misma imagen
  (`imagenes.LADO_MAXIMO_LECTURA`), y el tope de píxeles de entrada se mira en la cabecera
  antes de decodificar (`E-IMAGEN-01`, 400; `main._exigir_imagen_manejable`). Una ruta
  nueva que abra un documento para la IA pasa por `_preparar_para_ia`, y no abre los bytes
  por su cuenta. `test_memoria_lectura.py` fija el pico (55 MiB con una foto de 12 MP y el
  diagnóstico de Pruebas prendido). Las lecturas simultáneas por proceso tienen **cupo**
  (`LECTURA_CUPO`, 2; `LECTURA_ESPERA_S`, 45): el pedido espera su turno y solo pasado el
  tope contesta 503 `E-SERVIDOR-04`. `Preparado` no guarda imágenes PIL, solo bytes.
  **Solo se lee una imagen JPG, PNG o WEBP o un PDF**: todo otro archivo (TIFF, BMP,
  GIF, HEIC, SVG, texto, vacío, un JPEG de variante no admitida) se rechaza ANTES de
  cualquier otro trabajo con `E-IMAGEN-02` (400) y no sale hacia ningún modelo. El tipo
  sale del CONTENIDO (`imagenes.tipo_de_documento`, solo cabecera), nunca de lo que declara
  el cliente, y el tipo de medio que recibe la IA es el detectado. Rige en los tres modos del
  enmascarado y con `MOCK_EXTRACTOR=1`: lo aplica `main._exigir_imagen_manejable` en
  `_preparar_para_ia` y, por si una ruta se olvida, `extractor.preparar_imagen` falla con
  `FormatoNoAdmitido`. Una ruta nueva que mande un documento a un modelo pasa por una de las
  dos; lo vigila `test_formato_lectura.py` (con `ast`). Los tests que suben un archivo usan
  `documentos_muestra.py`, no relleno.

- **Logos sin fondo blanco forzado**: un PNG con fondo transparente se ve
  transparente de verdad; si un sindicato quiere fondo de color, lo sube ya
  incluido en el archivo. Excepción: el círculo de iniciales de fallback (sin
  logo cargado) sí conserva fondo, porque no es un logo real.
- **Sistema de módulos habilitables** (`modulos.py`): el admin de plataforma
  elige por sindicato qué funcionalidades tiene activas (catálogo en
  `MODULOS`, los de origen en `MODULOS_INICIALES`). Trabajadores y
  Seccionales quedan SIEMPRE visibles, no dependen de ningún módulo. El
  backend rechaza (403, `_exigir_modulo`) igual que esconde el botón — no
  alcanza con ocultar en el cliente. **La ficha del sindicato en
  `/plataforma` solo cambia los módulos que MOSTRÓ** (`modulos_ofrecidos`,
  una casilla oculta por módulo; `main._modulos_tras_editar`): una pantalla
  abierta antes de que un módulo existiera no lo apaga al guardar. Así se
  perdió «Tu día» en La Bancaria (2026-10-24). Cualquier feature grande nueva evalúa
  primero si necesita su propia entrada acá (opt-in, no en
  `MODULOS_INICIALES`) en vez de estar siempre encendida para todos.
- **Toda respuesta del servidor que la pantalla del afiliado lee pasa por
  `pedirJson()`** (2026-11-06, `templates/trabajador.html`): un 502/503/504 de
  Render trae HTML, y `await r.json()` a pelo mostraba «Unexpected token '<'».
  `pedirJson` convierte red caída, cuerpo que no es JSON o 5xx sin cuerpo de la app
  en «El servidor no respondió» con el código HTTP, y deja pasar los errores E-...
  de siempre. Un fetch nuevo del flujo del recibo lo usa (`test_recibo_afip_2011.py`
  lo verifica). Un 502 no es una excepción de la app: se confirma con el log de
  Render antes de buscarle causa al código.

- **Postgres y nada más, en todos lados** (2026-09-11). Desarrollo local
  con el `docker-compose.yml` de la raíz desde 2026-08-16, y desde el
  11-09 también **la suite**: `conftest.py` crea una base Postgres
  descartable por proceso de pytest, le arma el esquema y la borra al
  terminar. El SQLite de los tests se fue porque daba por buenos defectos
  que Postgres no perdona — el mismo día encontró tres, entre ellos una
  clave foránea a un sindicato inexistente y un test del dashboard que
  afirmaba MIN/MAX donde la app real devuelve percentiles. Detalle en
  "Afuera SQLite" de HISTORIAL.md.
- **Aislamiento total entre sistemas de trabajador y empleador**: cuando un
  concepto existe para los dos actores (notificaciones, trámites), se
  duplican tablas y rutas en vez de compartirlas, a costa de más código
  repetido — decisión explícita, no un default del proyecto.
- **Los modales se mueven en escritorio** (`static/modales.js`, 2026-09-13):
  se arrastran del encabezado (o del título si no tiene), quedan siempre
  enteros dentro de la ventana y vuelven a su lugar al cerrarse. Un solo
  archivo compartido, delegado en `document` (los modales se llenan con
  innerHTML, cualquier enganche al abrir se perdería) y apagado en teléfono,
  donde el modal es una hoja pegada al borde. Una FAMILIA nueva de modal tiene
  que sumarse a `CAJAS` de ese archivo y al cursor de marca.css; `test_modales.py`
  verifica que toda plantilla con modales cargue el script.
  **Y entran con movimiento** (2026-10-13, `static/movimiento.css` + el segundo
  bloque de modales.js): la entrada es CSS, la salida la sostiene el script
  con `mov-sale`, el contenido se arma en cascada, lo que dice "Cargando…" se
  dibuja como la forma de lo que viene y la caja crece de a poco al llegar el
  detalle. Ninguna función de abrir o cerrar se tocó. Una familia nueva suma
  su fondo a `FONDOS_MOV` y sus reglas a movimiento.css (lo verifica el mismo
  test); el "Ver" del Panel queda afuera a propósito. Las pestañas de las
  cuatro apps y las vistas que cambian adentro de una pestaña sin ser modales
  (los trámites del afiliado y de la empresa) llevan `data-mov-vista` y
  reciben lo mismo, menos el crecer de a poco; una pestaña nueva tiene que
  llevarla (lo verifica `test_modales.py`). Reglas en la skill `diseno-mi-trabajo` → "Movimiento".
- **Patrón portada + panel interno**, repetido para los 3 roles con login
  (`/app/inicio`+`/app`, `/admin/inicio`+`/admin`, `/empresa/inicio`+`/empresa`)
  — cualquier rol nuevo que se agregue debería seguir el mismo patrón.
- **La hora de la app es la de Buenos Aires, no la del servidor**
  (`fechas.py`, 2026-09-11). Render corre en UTC: `datetime.now()` da tres
  horas de más y `date.today()` cambia de día a las 21:00 de Argentina, así
  que toda vigencia por fecha terminaba tres horas antes de lo que decía
  (una noticia "hasta el 30" desaparecía a las 21:00 del 30) y los sellos de
  tiempo posteriores a esa hora quedaban con la fecha del día siguiente. En
  el código de la app **no se llama más a `datetime.now()` ni a
  `date.today()`**: se usa `fechas.ahora()/hoy()/hoy_texto()/ahora_texto()`.
  Lo verifica `test_fechas.py`, que recorre los módulos y falla nombrando al
  que se saltee la regla — fail-closed, un archivo nuevo entra solo a la
  lista. Los datos escritos ANTES del fix quedaron en UTC: no se migraron
  (detalle en HISTORIAL.md).

- **Una sesión de base por request; ningún helper abre la suya si recibe
  una** (2026-09-19): un request nunca tiene más de UNA conexión del pool
  tomada a la vez. Abrir `db.get_session()` adentro de otra sesión abierta
  --un helper que "resuelve" un dato con la suya, un guardián de permisos--
  retiene dos conexiones por request y, con un pool de 10, cinco requests en
  vuelo lo traban: así se colgó Pruebas el 2026-09-18. Un helper que necesite
  la base recibe la sesión (o el dato ya resuelto), y lo que hay que resolver
  antes de abrir la sesión del endpoint se resuelve antes (`dashboard._resolver`
  para los filtros de empresa/afiliado). `test_dashboard_concurrencia.py` lo
  verifica sobre los endpoints del panel. Detalle en HISTORIAL.md.

- **Los bytes de la base nunca viajan si nadie los pide** (2026-11-05, PR #203
  a #206). Toda columna `LargeBinary` queda diferida a nivel del mapeo
  (`db._diferir_columnas_de_bytes`): una fila se trae sin ella y solo se carga si
  el código la lee adentro de la sesión. Para medir una imagen o preguntar si
  existe se usa `octet_length(...)` o `IS NOT NULL` en SQL, nunca el atributo.
  `test_paginas_sin_bytes.py` captura el SQL de las pantallas y falla si una
  columna de bytes viaja. Con 200 lectores, un logo de 1 MB leído en cada pedido
  clavaba el pool. Aparte, PBKDF2 baja a 300.000 vueltas por decisión de SDN con
  medición (600k costaba 0,6 a 1 s de CPU por login; rehash al próximo login).

- **PBKDF2 a 300.000 vueltas** (2026-11-05, decisión de SDN, `auth.ITERACIONES`,
  `auth.necesita_rehash`): con 200 lectores logueándose, el hash a 600k comía el
  CPU del web. Los hashes viejos (600k y 100k) se siguen validando y se rehashean
  al próximo login en los cuatro ingresos (`test_pbkdf2_300k.py`). Lo que protege
  de verdad es el largo de la clave más el freno por IP. H-0009 sigue Solucionado.

- **Caché de prompt del extractor encendido** (2026-11-05, PR #208,
  `EXTRACTOR_CACHE=1`, se lee en cada llamada): −25 % de costo por recibo
  (US$ 0,0178 contra 0,0237) y lectura más pareja; `UsoIA` guarda los tokens de
  caché y `precios_ia` cobra 0,1× la lectura y 1,25× la escritura. Vuelta atrás:
  la variable en 0. Va con la regla de la línea «no remunerativa» en el `ESQUEMA`
  (el lector ya era no determinista antes de la caché).

- **Sonnet 5.5 es el modelo de lectura de recibos, no Haiku 5.5** (2026-11-05):
  con 600 recibos reales de La Bancaria Haiku cuesta 12 veces menos pero no es
  más rápido (mediana 9,0 s contra 7,4 s) y lee exacto algo menos (98,0 % contra
  99,8 %); una lectura inexacta es una diferencia inventada contra un afiliado.
  Se elige en `/plataforma` (`db.modelo_ia("recibos")`); se reevalúa si el costo
  llegara a pesar.

- **Los datos personales del afiliado tienen UN SOLO dueño: la persona**
  (2026-09-22). Nombre, domicilio, teléfono y mail viven en
  `CuentaTrabajador` (una fila por CUIL); `Trabajador` quedó con lo que
  cambia de un gremio a otro (seccional, credencial, CUIT del empleador,
  activo, registrado). **La fila de la persona existe desde que el CUIL
  entra al PADRÓN, no desde que se registra**: `clave_hash` vacío significa
  "todavía no eligió clave" y no deja entrar. Toda escritura pasa por
  `db.guardar_datos_personales` / `db.asegurar_cuenta`, y toda lectura del
  padrón por `db.padron_del_sindicato` o un JOIN por CUIL -- nunca una
  columna local. Antes había una copia POR SINDICATO y las cuatro puertas no
  escribían igual (el registro copiaba a todos los empadronamientos, el
  perfil solo al activo), así que el mismo CUIL terminaba con dos nombres y
  dos direcciones. **El registro pide exactamente los mismos campos que el
  perfil** (lo verifica `test_datos_personales.py` contra la firma de las dos
  rutas). Consecuencia buscada y dicha en pantalla: lo que corrige el admin
  de un gremio lo ven el afiliado y los otros gremios. El empleador **todavía
  no** se unificó (sigue con su bloque por sindicato, y con el domicilio como
  texto libre) -- ver BACKLOG.md. Detalle en HISTORIAL.md.

- **El domicilio laboral es del EMPADRONAMIENTO, no de la persona**
  (2026-12-03, decisión de SDN; primer pedido de La Bancaria). Seis columnas
  `lab_*` en `Trabajador` (`geo.CAMPOS_DOMICILIO_LABORAL`): los mismos campos
  visibles que el domicilio personal, sin mapa ni coordenadas. Es opcional;
  si se carga algo, provincia y localidad son obligatorias
  (`geo.faltan_domicilio_laboral`). Lo cargan el alta y la edición del panel
  -- siempre, aunque el padrón no responda por la cuenta, porque no es un
  dato personal -- y el afiliado desde su perfil, para el sindicato activo.
  **No** está en el registro (excepción declarada en
  `test_datos_personales.py`), ni en la alta masiva ni en XSII. Detalle en
  HISTORIAL.md, «Domicilio laboral del afiliado».

- **El afiliado tiene `apellidos` y `nombres` por separado; `nombre` es el
  compuesto «Apellidos, Nombres»** (2026-12-03, decisión de SDN). Las dos
  columnas viven en `CuentaTrabajador`. `nombre` NO se borró y sigue siendo
  lo que se muestra, se busca y se ordena: ninguna lectura cambió. La única
  escritura sigue siendo `db.guardar_datos_personales`: con `apellidos` y
  `nombres` arma el compuesto (`nombre_persona.componer`); con solo `nombre`
  (alta masiva, XSII, cargadores, tests) lo guarda y lo parte SOLO si tiene
  exactamente una coma (`nombre_persona.partir`). **No se adivina**: un dato
  viejo sin coma queda «sin partir» (los dos campos vacíos) y los formularios
  lo precargan con una sugerencia y un aviso para que una persona la revise.
  El primer nombre de los saludos sale de `nombre_persona.primer_nombre`,
  nunca de `split(" ")[0]`. Panel, perfil y registro piden los dos campos;
  las tres rutas siguen aceptando `nombre`. Detalle en HISTORIAL.md,
  «Apellidos y nombres».

- **`blob:` no se saca de la CSP** (`main.CSP`, 2026-09-22): va en `img-src`
  y en `media-src` porque es lo que la app usa para mostrarle a una persona
  el archivo que acaba de elegir, antes de subirlo (la foto de perfil se
  achica en un `<canvas>` y para eso primero se carga en un `<img>`). Sin
  `blob:` el navegador bloquea ese `<img>`, salta `onerror` y la pantalla
  dice "no se pudo leer la imagen" sin que el archivo haya llegado nunca al
  servidor: un error que no deja rastro en ningún log porque no hubo
  request. Así se rompió la carga de foto de perfil del 2026-09-20 al
  2026-09-22, en las apps de trabajador y de empresa.

- **Reportes: los recibos no enviados llegan al sindicato anonimizados y
  solo con cláusula firmada** (2026-09-24). La pestaña Reportes lista TODOS
  los recibos verificados; de los que el afiliado no envió no sale nombre,
  CUIL ni empresa, y la búsqueda por CUIL/nombre busca solo entre los
  enviados (si no, el filtro identificaría la fila anónima). Esas filas --en
  Reportes y en el explorador del Panel-- aparecen solo si
  `Sindicato.clausula_confidencialidad`, que marca plataforma con el
  contrato ya cargado. Los números y gráficos del Panel cuentan todo, con o
  sin cláusula (decisión de Sd). `EnvioSindicato` sigue existiendo como la
  prueba de afiliado cotizante (art. 21 bis); ya no tiene pestaña propia.

- **Un documento que no es del CUIL logueado se corta APENAS SE LEE, no al
  confirmar** (2026-09-14): `/api/leer` (recibo) y `/api/aportes`
  (comprobante de ARCA) comparan el CUIL leído contra el de la sesión con
  `validador.cuiles_distintos()` antes de devolver nada — E-RECIBO-04 y
  E-APORTE-03. Antes el recibo ajeno se leía entero y la pantalla de
  confirmar mostraba nombre, CUIL, empleador e importes de otra persona; el
  comprobante ajeno además se guardaba como semáforo propio. El chequeo de
  `/api/validar` SIGUE además de este: esa ruta se puede llamar sola con
  cualquier payload. Una ruta nueva que lea el documento de una persona suma
  el suyo. **Lo mismo vale para lo que el afiliado manda al sindicato**
  (`/api/reportar`, `/api/enviar-sindicato`, XSK H-0021, 2026-10-10): el CUIL
  sale de la sesión y el recibo tiene que ser suyo (`_envio_del_afiliado`,
  `_recibo_propio`); antes un afiliado podía marcar como enviado el recibo de
  otro. Detalle en HISTORIAL.md.

- **Todo cambio visual aplica a los DOS modelos de diseño, salvo indicación
  en contrario** (SDN, 2026-10-25). Si se ofrecen `laguna` y `noticiero`, los
  dos se mantienen al día: un ajuste de encabezado, botón, logo, color o
  espaciado se resuelve en ambos (hoja de cada modelo en `static/temas/`) y se
  revisa en ambos antes de dar el trabajo por hecho. Una condición escrita
  para uno solo (`apariencia.tema == 'laguna'`) es una señal de alarma. Ej.:
  el logo en tono oscuro de `_encabezado.html` se había hecho solo para
  Laguna y Noticiero (encabezado gris claro) seguía con el logo invisible.

- **La foto de portada se guarda en gris Y en color; cuánto color se ve lo
  elige el sindicato por modelo, nunca por foto** (2026-10-29, pedido de
  los sindicatos, definido por SDN). `fotos_tema.normalizar` saca las dos
  versiones del mismo achique; la portada pone la de color ENCIMA de la
  normalizada con la opacidad del nivel (`fotos_tema.SATURACIONES`: 0, 25,
  50, 75, 100), no un `saturate()` sobre la original: a 0 % tiene que verse
  exactamente como antes, y los velos del modelo siguen arriba. Una foto sin
  versión en color se muestra normalizada aunque el nivel pida color.
  **Las fotos de Noticias y Beneficios siguen la misma regla** con su
  propio nivel por modelo (`Sindicato.saturacion_publicaciones`), que rige
  solo donde el modelo las usa de ambiente (tapa y carrusel de la portada);
  abiertas, se ven tal cual se subieron. Detalle en HISTORIAL.md, "Las
  fotos de los modelos, también en color" y "Las fotos de noticias y
  beneficios, en gris o en color".

- **La foto de portada la sube el sindicato en Apariencia; plataforma solo
  mantiene una biblioteca global opcional** (2026-11-06, pedido de SDN: subir
  la foto sin depender de que plataforma la cargue antes; en La Bancaria la
  portada «no se veía» porque la biblioteca de Pruebas no tenía nada para
  ese gremio). `FotoTema.sindicato_id`: NULL = biblioteca global (las de
  siempre, sin cambios); con valor = foto PROPIA de ese sindicato, que solo
  él lista, edita, borra y elige (un id ajeno o global por las rutas
  `/admin/apariencia/fotos*` es **404**, nunca 403; `db._foto_del_ambito`).
  Una propia nace disponible (`publicada=True`, sin borrador ni alcance).
  `/plataforma/fotos-tema` lista y toca solo las globales. `GET
  /foto-tema/{id}` y `/color` sirven una propia como una publicada (decorado
  de la app, no secreto; el aislamiento está en listar/editar/borrar/elegir).
  El selector de Apariencia lista primero las propias y después las globales
  disponibles; «Automática» = la más nueva de esa lista. **Un solo lugar
  para las reglas de imagen**: formato, 8 MB, 600 px mínimo, lado largo
  1.600, 40 Mpx y los niveles de color viven en `fotos_tema.py`
  (`reglas()`, global de Jinja `fotos_reglas`); los textos de ayuda y los
  topes del JS de las dos pantallas los leen de ahí, nunca a mano
  (`test_fotos_admin.py` lo verifica). Las dos puertas pasan por
  `main._normalizar_foto_subida` (`fotos_tema.normalizar`; son excepciones
  declaradas en `test_imagenes.py`). Detalle en HISTORIAL.md.

- **Dos modelos de diseño; la elección de la persona vive en su CUENTA**
  (2026-10-23, `PLAN_TEMAS.md`). `laguna` (162) por defecto y `noticiero`
  (147); cada persona cambia el suyo (afiliado: `CuentaTrabajador.tema`;
  operador: `CuentaPanel.tema`; empresa: `CuentaEmpleador.tema`, y usuario
  de plataforma: `UsuarioPlataforma.tema`, los dos desde 2026-10-25; plataforma
  va siempre con la paleta de Colm3na), vacío = el que eligió su sindicato (`Sindicato.tema_afiliados`
  / `tema_panel`; la empresa toma el de afiliados). La **paleta** (colores de
  Colm3na o del sindicato) la decide el sindicato, nunca la persona. Un valor
  fuera del catálogo no se guarda y, si aparece en la base, vale el por
  defecto. Las fotos se normalizan al subirlas y el color lo pone el modelo.
  **La opción seleccionada de un menú no se marca con una barra o corchete de
  color a un costado** (SDN): se pinta en el color del modelo.
  **No hay más «portada clara»** (2026-10-25): la portada la pinta el modelo,
  las tres portadas van siempre `oscuro` y las columnas `portada_clara` /
  `admin_portada_clara` quedaron en la base sin uso (`test_portada_clara.py`).
  Los avisos de error de los ingresos van en rojo fijo, nunca en el acento.

- **El CUIL/CUIT cumple el módulo 11 donde NACE, y no se cambia desde una
  edición** (2026-10-10, `PLAN_CUIT_MOD11.md`, primera medida de la serie
  XSK). Es el campo más importante del modelo y entre tablas se une POR
  TEXTO, sin claves foráneas. El verificador (`cuit.py`) se exige en las
  altas, la carga masiva, el registro de afiliado y de empresa, y los datos
  de sindicato y usuarios (E-IDENT-01/02); donde se REFERENCIA un número que
  ya existe (logins, reset de clave, filtros, criterios de notificación) se
  busca tal cual, para que los sintéticos de los lotes —inválidos y que
  quedan así— sigan entrando. Lo que lee la IA no se bloquea por el
  verificador. Un número ya cargado **no se cambia desde el panel**
  (E-IDENT-03): cambiarlo en una sola tabla cortaba la cuenta, los recibos y
  los trámites de la persona; la única vía es `regularizar_cuit.py`, que lo
  cambia en todas a la vez y no reescribe bitácoras. Una puerta de alta nueva
  usa `_cuil_mal`/`_cuit_mal` de main.py (`test_cuit_puertas.py` clasifica
  con `ast` toda ruta POST que reciba un CUIL/CUIT).

- **El enmascarado es "mejor esfuerzo" y nunca estorba al análisis**
  (2026-09-24, definición de SDN, **reemplaza la línea roja 2 y el §6 de
  `PLAN_ENMASCARADO.md`**). El objetivo del análisis de recibos es ser lo
  más preciso, confiable y viable posible en tiempo y recursos; tapar los
  datos personales antes de la IA es un agregado a la confidencialidad que
  ya existe, no una condición. Por eso: tiene que ser liviano; si un dato no
  se pudo tapar o quedó en duda (fuga, CUIL no encontrado, OCR que falla o
  no está), **el recibo se analiza igual** y queda un registro para revisar
  después; si el cupo del OCR está lleno o se pasa de su tiempo máximo, no
  se espera: sale sin tapar y se registra. Se tolera la fuga eventual de un
  CUIT o un nombre -- no se construye una jaula de acero. Mejor esfuerzo es
  para un documento admitido que no se pudo tapar: un formato no admitido no se analiza
  ni sale (`E-IMAGEN-02`). Lo que NO se
  relaja es la verificación de pertenencia (un CUIL ajeno leído localmente
  corta como E-RECIBO-04): es seguridad, no enmascarado.

- **Una persona, una clave para el panel de todos los sindicatos**
  (2026-10-17). La clave del operador vive en `CuentaPanel` (una fila por
  CUIL), no en cada `UsuarioSindicato`: el usuario dice dónde trabaja y con
  qué rol, la cuenta con qué clave entra. Quien está en el panel de más de un
  sindicato entra con su única clave y **elige a cuál después del login**
  (`/admin/elegir`, token firmado de 10 minutos; "Cambiar de sindicato" en la
  portada), como el afiliado con pluriempleo. **La clave la fija el primer
  sindicato que da de alta a la persona**: los que la suman después no la
  pisan (si pudieran, el admin de un gremio entraría al panel de otro con una
  clave elegida por él). Lo garantiza el enganche
  `db._mover_clave_a_la_cuenta` en el modelo, así que ninguna de las cinco
  puertas de alta puede crear una segunda clave: la fila queda SIEMPRE con
  `clave_hash` vacío. Es una credencial aparte de la del afiliado. El
  sindicato no ve en qué otro gremio trabaja la persona (aislamiento);
  plataforma sí, en "Usuarios de los paneles". Antes el login probaba la
  clave contra la primera fila con ese CUIL en cualquier sindicato, y quien
  estaba en dos entraba a uno solo. Detalle en HISTORIAL.md, "Una clave por
  persona en el panel".

- **El registro se confirma por mail y el nivel de fiabilidad es dato de la
  cuenta; ningún nivel esconde nada en la app** (2026-10-11,
  `PLAN_REGISTRO.md`, segunda medida de la serie XSK, cierra H-0017). Tres
  pasos: CUIL + captcha + freno → código de 6 dígitos al **mail del padrón**
  (`CuentaTrabajador.mail_padron`, lo escribe SOLO el sindicato) o, si no hay
  y el sindicato lo acepta (`Sindicato.acepta_mail_declarado`), a un mail que
  la persona declara (`mail_declarado`, confirmado) → clave y datos. **Tres
  mails y no se mezclan**: `mail` es el de CONTACTO (lo edita la persona, no
  sirve para códigos), `mail_padron` el del sindicato, `mail_declarado` el
  confirmado por la persona. Niveles 1 a 4 (`nivel_fiabilidad` + `nivel_origen`,
  `db.subir_nivel` única escritura, nunca baja): 1 CUIL en el padrón, 2 mail
  confirmado, 3 recibo propio **leído por la IA en `/api/leer`** (no en
  `/api/validar`, cuyo payload lo arma el cliente), 4 confirmado por el
  sindicato. El sindicato ve el nivel en Trabajadores y Empleadores y actúa:
  confirmar identidad, restablecer una clave temporal (se muestra una vez,
  obliga a cambiarla en el primer ingreso). **Un sindicato solo responde por
  una cuenta si la persona ya estaba en SU padrón cuando la creó**
  (`Trabajador.registrado`; `db.padron_responde_por`): si no, no le
  restablece la clave, no la confirma, no le pisa los datos ni el mail del
  padrón, y el panel no le muestra el nivel (un admin puede cargar CUALQUIER
  CUIL, es público). Recuperación de clave autoservicio solo al mail del
  padrón; la respuesta es la misma haya o no cuenta. **Canal de mail apagado
  = las demos siguen**: el registro nace nivel 1 visible (D9). Captcha
  (Turnstile) y la CSP ensanchada SOLO en `/ingresar*` (`RUTAS_CON_CAPTCHA`),
  única excepción a "nada externo" (D7). El estado entre pasos viaja en
  `auth.firmar_paso`/`leer_paso`, nunca en campo oculto ni cookie plana.
  Riesgo residual aceptado (H-0022): el registro y la recuperación revelan
  si un CUIL está afiliado o tiene mail del padrón; lo encarecen captcha y
  freno, lo cierra el perímetro. Detalle en HISTORIAL.md, "Registro
  confirmado por mail".

- **Un campo de Trámites tiene INGRESO y VALIDACIÓN, por separado**
  (2026-10-18, definición de SDN). El **ingreso** dice de dónde sale el
  valor: lo carga el afiliado, se **extrae** de un dato (`Extraer`: la edad,
  el número de credencial, una columna de lista) o se **calcula** con una
  fórmula (`Calcular`). El único chequeo del ingreso es el intrínseco: no se
  cargó, o no se pudo extraer. La **validación** es aparte y opcional
  (`Validar …`): contra un valor fijo, un rango, otro campo del formulario,
  un dato del afiliado o una lista, o una fórmula; bloquea o avisa. Un campo
  sin validación es declarativo: se toma como está. Los requisitos para
  iniciar son «Validar antes de abrir». En lo guardado NO cambió nada: un
  extraído o calculado sigue siendo `tipo_dato = "calculado"` y su ingreso
  es la función marcada `ingreso` (`validaciones_tramite.ingreso_de`); lo
  demás de su lista son validaciones comunes. **Lo propuesto se muestra y
  el afiliado puede corregirlo**: al tocarlo la app le avisa que el dato
  está registrado; si es un dato PROPIO de la persona (`DATOS_PROPIOS`:
  fecha de nacimiento, provincia, localidad) el cambio se actualiza en su
  perfil (`db.actualizar_dato_personal`); si es del sindicato o un cálculo,
  queda anotado en las advertencias del trámite para quien lo evalúa, y el
  trámite sigue. Los datos del sistema se nombran por familia,
  **`sistema.afiliado.<dato>`** (`sistema.<dato>` sigue valiendo en lo ya
  guardado; mayúsculas indistintas). Detalle en HISTORIAL.md, "Ingreso y
  validación".

- **Lo que plataforma guarda de un tercero va cifrado, con la clave fuera de
  la base** (2026-12-03, `secretos.py`, `SECRETOS_CLAVE`). Hoy son las
  credenciales de MercadoPago de cada sindicato. No se deriva de
  `SESSION_SECRET` a propósito: rotar ese secreto no tiene que dejarlas
  ilegibles. Un valor guardado **nunca vuelve por ninguna ruta** ni va al log
  ni a `LogPlataforma`: la pantalla solo sabe si está cargado, quién lo cargó
  y cuándo (y `legibles`, si la clave de hoy lo puede leer). Las carga solo
  un usuario nominal de plataforma.

- **Ninguna llamada a un tercero se hace con una conexión de la base tomada**
  (2026-12-03, QA de Eventos y de Afiliación): MercadoPago, el mail, Didit y
  la IA se llaman después de cerrar la sesión, y lo que haya que guardar con
  la respuesta va en otra. Un tercero lento con la conexión tomada es el
  cuelgue del pool del 2026-09-18 por otro camino. Y **el tope de un gasto se
  anota antes de gastar**, no después: si no, los pedidos en paralelo pasan
  todos.

## Estado actual (actualizado 2026-10-23)
Todo lo listado acá está mergeado a `main` y desplegado en Pruebas (Render
sigue `main`, cada push redeploya), **incluido el punto 21**, que ya se portó
sobre `main`.

**La demo es idéntica a Pruebas desde el 2026-10-23, código Y datos** (PR #154,
merge `261a261`; Trabajador 0.47.01, Admin 0.65.01, Plataforma 0.52.03). Esta
vez no se migró la base de la demo: se la **reemplazó por una copia de la de
Pruebas** (ya en head), con un Job de Render dentro del servicio de la demo
(`pg_dump` del origen por la URL interna + `pg_restore --clean
--single-transaction`), y después se promovió el código. Se vaciaron las tablas
propias de Pruebas (`imagenenmascarado`, `suscripcionpush`, `planprogramado`,
`cambioplan`, `codigoverificacion`, `testcarga`). **Respaldo de la demo
anterior**: la base `mitrabajo_db_respaldo_20261023` en el mismo servidor
(borrarla cuando ya no haga falta). Ese mismo día, en los DOS entornos, se
borraron la UOM y la gastronómica viejas y se recargó la demo con
`cargar_demo.py` + el lote de la UOM (respaldo previo en
`<base>_respaldo_20261023b` de cada servidor); en la Demo además se borró
"Sindicato de Pruebas -- Carga", que en Pruebas sigue para los tests de carga. Con eso la demo quedó además con los
CUIL/CUIT regularizados (cierra H-0020 en la práctica). La demo lleva
`ENMASCARADO=activo` como Pruebas. **En demo, `/entornos` y `/entornos/xsanders`
responden 404 a propósito** (solo existen donde hay
distintivo de entorno), y el login genérico de plataforma está apagado: se
entra con usuario nominal. Detalle en BITACORA.md y en HISTORIAL.md
("La demo, copia de Pruebas"). El 2026-12-02 se promovió `main` a la Demo
(tag `demo-2026-12-02-v0.64.04`, Trabajador 0.64.04 / Admin 0.81.06 /
Plataforma 0.92.08): solo código; los datos de la Demo no cambiaron salvo las
migraciones. El 2026-12-03 se volvió a promover (tag `demo-2026-12-03-v0.64.04`,
Plataforma 0.92.10, sin migraciones): la Demo atiende en `demo.micolmena.com.ar`
y su dirección de Render reenvía ahí.

**SPRINT_REFORMA.md (adaptación a la Reforma Laboral, Dto 407/2026) —
COMPLETO**, los 5 puntos de los dos sprints originales: extractor bi-formato
(clásico + Anexo III, con `contribuciones_patronales`/`costo_laboral_total`/
`ultimo_deposito`), tope sindical 2% configurable solo por plataforma
(`test_tope_sindical.py`), alerta temprana por fecha de último depósito en
el semáforo, contenido real de Capacitación, y el flujo de envío consentido
al sindicato con disclaimer (`/api/enviar-sindicato`, acredita afiliado
cotizante art. 21 bis Dto 407/2026). El archivo `SPRINT_REFORMA.md` en la
raíz documenta el plan tal cual se escribió — no se actualiza
retroactivamente, esta sección es la fuente de verdad sobre qué ya está hecho.

**Por orden cronológico, todo lo construido DESPUÉS de SPRINT_REFORMA.md**
(pedidos nuevos del usuario, ninguno estaba en el plan original; el detalle
técnico completo de cada uno está en HISTORIAL.md, buscar por el mismo título):
1. Migración a Postgres (Render gestionado).
2. Rediseño de interfaz v1 — portada con tarjetas + sistema de 4 colores.
3. Sistema de módulos habilitables por sindicato.
4. Notificaciones (sindicato → trabajador, dirigidas por CUIL/empresa/seccional/provincia).
5. Trámites (formularios dinámicos, numeración de expediente, 5 estados).
6. Rediseño visual "modelo Nike" — vidrio/grano/tipografía condensada, portada clara/oscura por sindicato.
7. Topes de base imponible (art. 9 Ley 24.241) en jubilación/INSSJP/obra social.
8. **Empleadores** — cuarto actor completo: CRUD, login propio, notificaciones y trámites externos, mirror aislado del sistema de trabajador.
9. Portada de `/empresa` con tarjetas, perfil de empleador editable con foto, globos de notificaciones propagados por los 3 niveles de UI.
10. Ajustes puntuales: recibos reportados también cuentan para el padrón de afiliados cotizantes; estado "INFORMADO" de ARCA; popup de cambio de estado en Trámites (reemplazado por el punto 11).
11. **Chat de Trámites estilo WhatsApp** — reemplaza Notas+Historial por un hilo cronológico único con modal para leer/responder/cambiar estado.
12. **App del trabajador instalable (PWA)** — manifest + ícono de Colm3na + banner discreto de instalación, con fallback instructivo en iPhone y link fijo independiente de la cadencia — detalle en HISTORIAL.md.
13. **Logo de plataforma en dos versiones** (fondo claro/fondo oscuro) + ícono de la PWA reemplazado por el arte oficial del manual de marca — detalle en HISTORIAL.md.
14. **Panel Sindical (dashboard)** — la función estrella para el admin de sindicato: KPIs, gráficos con cross-filtering, calendario pintable, semáforo por empresa y explorador de datos paginado, con modal "Ver" de detalle por fila; módulo opt-in `"dashboard"` — ver sección propia y HISTORIAL.md.
15. **Lotes de datos sintéticos para demo** (`cargar_lote_sindicato.py`, y su antecesor específico `cargar_lote_uom.py`): pueblan un sindicato con padrón, 5.000 recibos validados por el motor real, trámites con formulario y diálogo, notificaciones, noticias y beneficios — ver sección propia.
16. **Robots E2E con Playwright** (`e2e/`): pruebas de punta a punta contra la app real, con informe visual al final — ver sección propia.
17. **Validaciones en formularios de Trámites (Fase 1)** — capa de validaciones por campo (fuente `fija` + consistencia entre campos, bloquea/avisa) con rediseño "Expediente" del constructor y carátula+sello en la pantalla del trabajador — ver sección propia.
18. **Esquema visual "Hilo" en TODA la suite** (2026-09-03): nació en Notificaciones y Trámites del trabajador (bandeja como línea de tiempo, "Necesita tu atención", accesos grandes, barra de progreso; mockups de las 3 propuestas en `disenos/notificaciones-tramites-propuestas.html`) y después se extendió, sin tocar contenido, a las 6 pestañas de `/app`, portada y perfil del trabajador, y a Admin y Plataforma (portadas, cromo de los paneles, chips/modales/subtítulos). Vocabulario: tarjeta oscura con degradé base→primario + grano + filo ámbar, kicker en acento, títulos en condensada, hitos con línea, píldoras de estado, cifras en monoespaciada. En Admin/Plataforma las tablas siguen siendo tablas (decisión explícita). El Panel Sindical conserva su diseño propio — detalle por partes en HISTORIAL.md.

19. **Entornos separados, Etapas 0 y 1 de [`PLAN_ENTORNOS.md`](PLAN_ENTORNOS.md)
    COMPLETAS** (2026-09-03): `mitrabajo-demo` (URL de siempre) sigue la rama
    `demo` y solo cambia al promover; `mitrabajo-pruebas` sigue `main` y
    redeploya con cada push (~90 s), con su propio Postgres. Alembic corre
    solo en el deploy (Pre-Deploy Command). El ciclo entero se estrenó tres
    veces el mismo día. El flujo del día a día, en una página, está en
    [`FLUJO.md`](FLUJO.md). Lo que quedó de código: `cargar_marca_plataforma.py`
    (la marca vivía SOLO en la base de demo, así que todo entorno nuevo nacía
    con el placeholder viejo), `clonar_demo_a_pruebas.py` (excepción, con
    guardas que impiden invertir la dirección) y `pg_cliente.py`.
20. **Landing `/entornos` con PIN, Recursos y documentación técnica generada
    del código** (2026-09-07): la landing entera detrás de un PIN de ocho
    dígitos con pase de 30 días; debajo, Recursos (documentos versionados en
    `recursos/` + subidos a la base, con miniatura y fecha); y la
    documentación técnica reconstruida desde el código por
    `docs/generador/`, catalogada ahí. Mismo día se puso al día README,
    docstrings de db/main/auth y este archivo.
21. **Áreas, permisos granulares y ruteo de trámites (`SPRINT_AREAS_V2.md`)**
    (2026-09-11, rama `areas-permisos-v2`, **sin desplegar**): el panel del
    sindicato deja de ser todo-o-nada. Tres roles (Super Admin = Admin de
    Sede Central, Admin de Seccional, usuario de área), el área colgando de
    una seccional, catálogo de 18 secciones (`permisos.py`) separado de los
    módulos contratados, gateo fail-closed de las 73 rutas `/admin/*`,
    identidad del operador vinculada al padrón por CUIL (marca "empleado de
    sindicato"), trámites ruteados al área que declara el formulario, pase
    entre áreas por lista cerrada con todo el movimiento en el chat del
    trabajador, y responder + cambiar estado como un solo acto. La premisa
    se cumplió: los admins de hoy migran a Super Admin y no pierden nada.
    Siete fases, seis migraciones verificadas en Postgres con datos, 149
    tests nuevos en 10 archivos — ver la sección propia y HISTORIAL.md.

22. **Encabezado normalizado en toda la suite** (2026-09-13): antes cada
    pantalla armaba el suyo — el logo del sindicato salía en cuatro medidas
    distintas (76×76, 76×220, 61×170, 46×46), el orden sindicato/Colm3na se
    daba vuelta entre la portada y el panel, Colm3na aparecía en 6 de 12
    pantallas (y en la portada del afiliado se veía más grande que el
    gremio), y el título de la pantalla se decía dos veces. Ahora hay un
    parcial único (12 pantallas, incluida Resultados de encuesta) — ver la
    regla en "Decisiones tomadas" y el relevamiento en HISTORIAL.md.
23. **Costo en dólares de cada llamada a la IA, y el modelo elegible desde
    el panel** (2026-09-13): la solapa "Uso de IA" de `/plataforma` dice
    ahora cuánto costó y cuánto tardó cada lectura de recibo, con el precio
    congelado en la fila; plataforma elige el modelo de cada uso; y el banco
    de pruebas lee el MISMO recibo con varios modelos para comparar costo,
    tiempo y qué leyó cada uno — ver la sección propia y HISTORIAL.md.

24. **Techos del engine y cupo del Panel Sindical** (2026-09-19, rama
    `fix/panel-conexiones`, **sin desplegar**): el engine ya no espera
    indefinidamente. `pool_timeout` 5 s, `statement_timeout` 15 s e
    `idle_in_transaction_session_timeout` 30 s, todo por variable de entorno
    (`DB_POOL_SIZE` 5, `DB_MAX_OVERFLOW` 5, `DB_POOL_TIMEOUT` 5,
    `DB_STATEMENT_TIMEOUT_MS` 15000, `DB_IDLE_TX_TIMEOUT_MS` 30000; `0` apaga
    los de Postgres; tabla en `DESPLIEGUE_RENDER.md`). Las migraciones usan
    `db.engine_para_migraciones()`: sin esos techos y con `lock_timeout` 5 s. Un
    pool agotado o una consulta cortada devuelven **503 con JSON**
    (`E-SERVIDOR-01/02`), nunca 500 ni cuelgue. Los endpoints de agregados del
    Panel Sindical y el explorador corren con un **cupo por proceso**
    (`DASHBOARD_CUPO` 4, espera `DASHBOARD_CUPO_ESPERA` 2 s; sin lugar,
    `E-SERVIDOR-03`); el front pide de a 4 y reintenta un 503. `/healthz`
    (no toca la base) es el Health Check Path de Render; `/readyz` (`SELECT 1`)
    es para mirar a mano, nunca para el reinicio automático.

25. **Observabilidad** (2026-09-19, en construcción, solo Pruebas): plan en
    `docs/chat/2026-09-19-plan-observabilidad.md`. **Regla 0: el observador
    vive fuera de la app y de Render** -- Grafana Cloud (uptime, métricas,
    alertas) y Sentry (errores), todo gratis, avisos solo al mail de SDN y solo
    por excepción (cuatro eventos), con repetición cada 24 h. La app es la
    **puerta, no el motor**: la pestaña "Observabilidad" de `/entornos`
    (`observabilidad/panel.py`) muestra el semáforo y deja cambiar el mail y el
    intervalo; si la app cae, los avisos siguen saliendo. La configuración de
    Grafana vive como código en `observabilidad/config.json` +
    `aplicar_grafana.py` (idempotente; tokens por variable de entorno, nunca en
    el repo). Hecho: carpeta, punto de contacto y política anti-ruido, y el
    **monitor de uptime** (`aplicar_uptime.py`: `/healthz` y `/readyz` de Pruebas
    desde Ohio y São Paulo, con sus alertas; solo dispara si fallan todas las
    ubicaciones), el **colector de métricas de Render** (`colector_render.py`, en
    **dos vías que se cubren**: GitHub Actions cada 5 min, fuera de Render, y un
    hilo de la app, porque GitHub se atrasa; cada corrida re-manda la última hora
    y Grafana acepta puntos atrasados hasta ~1 h) con su **tablero** "Pruebas ·
    Estado general" y las alertas de 5xx, CPU, memoria y colector mudo. El Metrics
    Stream nativo de Render existe pero exige el plan Pro (USD 25/mes): se dejó
    como mejora. Secretos de Actions: `RENDER_API_KEY`, `GRAFANA_METRICS_TOKEN`.
    **El cron de GitHub no dispara** (más de 1 h en cero, aun en minutos no
    redondos): el colector tiene además un **disparador** (check de Grafana que le
    hace `workflow_dispatch` a GitHub cada 5 min, `aplicar_disparador.py`). Su token
    de GitHub **vence el 2027-01-31** (regenerado el 2026-12-02): hay alerta por mail 7 días antes
    (`aplicar_vencimientos.py`, `observabilidad/config.json` → `renovaciones`) y la
    pestaña lo muestra. Tabla completa de vencimientos en el plan de observabilidad.
    Se puede actualizar a pedido: enlace a GitHub en el tablero, botón en la pestaña
    Observabilidad, y una fila "En vivo" que consulta a Render directo (fuente
    Infinity `render-vivo`, que guarda la API key de Render en Grafana: al rotarla,
    volver a correr `aplicar_tablero.py` con `RENDER_API_KEY`).
    **Sentry** (`sentry_config.py`): manda solo los errores no previstos, con la
    referencia `ref` que la persona ve en pantalla, el rol y el ID del sindicato, y
    SIN cuerpos de pedidos, cookies, IP, variables locales ni nombres (un CUIL o CUIT
    suelto sí puede salir: decisión de SDN, es dato público). Variable `SENTRY_DSN`;
    sin ella no hace nada. Los errores se LEEN en la pestaña Observabilidad
    (`observabilidad/sentry_panel.py`, variable `SENTRY_AUTH_TOKEN` de solo
    lectura): indicadores, códigos y tabla de los últimos, con botón de error
    de prueba que verifica el camino de punta a punta. La pestaña también dibuja
    los gráficos del tablero de Grafana (`observabilidad/metricas_panel.py`, token
    de lectura) y el detalle de cada error de Sentry: para mirar no hace falta
    iniciar sesión en ninguno de los dos (regla: no se publican enlaces abiertos).
    Falta: métricas propias de la app, el detalle por sindicato y el resumen diario.
    **Telegram (2026-09-23)**: el bot `Colm3na_bot` recibe, gratis y sin
    librerías (`telegram.py`, un POST a `api.telegram.org`), tres cosas: las
    alertas de Grafana (segundo punto de contacto, `sdn-telegram`, creado por
    `aplicar_grafana.py` solo si el entorno trae las claves), cada error no
    previsto al instante desde el handler global (mismos datos que Sentry,
    sin personas, freno de 10 min por código) y el **resumen del día** a las
    21:00 de Buenos Aires (`resumen_diario.py`, hilo en la app, candado por
    día en la tabla `avisoenviado`). Botones de prueba en la pestaña
    Observación técnica. Cierra la decisión "Telegram" de la Sala de mando.
    **Ficha rectora: [`docs/OBSERVABILIDAD.md`](docs/OBSERVABILIDAD.md)** (reglas, claves y
    el procedimiento para replicar en Demo y Producción); versión ilustrada en Recursos.

26. **XSANDERS Security Kit (XSK)** (2026-09-20, rama `sprint/xsk`, en
    construcción): el método para llevar la plataforma a un estado de
    seguridad verificado antes del primer sindicato real, y para mantenerlo.
    Plan acordado en [`PLAN_XSK.md`](PLAN_XSK.md): diez etapas, nueve ejes
    (IDS, AUT, ENT, IA, DAT, DIS, INF, OBS, LEY —el último es Ley 25.326,
    porque la afiliación sindical es dato sensible por definición legal—),
    riesgo = probabilidad × daño con complejidad como segundo criterio, y un
    criterio de salida explícito (nada Crítico ni Alto abierto). **Code es el
    ejecutor** (revisión de código, estático, dinámico contra Pruebas/Demo,
    perímetro por API); la página `/entornos/xsanders` (todavía no existe)
    será el registro. Hallazgos y corridas son archivos en el repo, no
    tablas. **Bloques 0 y 1 hechos**: método, motor, skill y etapa 0;
    relevamiento con SDN (`relevamiento.md`: activos V1–V9 en su orden,
    actores A1–A10, decisiones R1–R9 — entre ellas usuarios de plataforma
    nominales, niveles de fiabilidad de registro 1–4, Colm3na como
    encargado del tratamiento), mapa técnico generado del código
    (`mapa.md`: 226 rutas, 30 públicas, 20 observaciones O1–O20) y modelo
    de amenazas STRIDE por activo (`amenazas.md`). Lo que más pesa según el
    modelo: la **identidad del trabajador/empleador viaja en una cookie sin
    firma** (`cuil_trab`/`cuit_emp`, O2) y `SESSION_SECRET` /
    `PLATAFORMA_PASSWORD` tienen default en `auth.py` (O1/O3). **Bloque 2
    hecho**: alcance de la iteración 1 (`alcance.md`: AUT → IDS → DAT → INF
    → DIS, más ENT-01 y LEY-01), catálogo de 30 tests en los nueve ejes
    (`xsk/catalogo/`), y la solapa **"Seguridad" de `/entornos`**
    (`/entornos/xsanders`, lectora del registro: banner de salida a
    producción, tira de etapas, ranking por riesgo, cobertura por eje;
    `xsk/motor/tablero.py` arma el resumen, gate del PIN, 404 en demo).
    **Bloque 3, primera pasada hecha** (revisión de código + estático, sin
    tocar entornos): **18 hallazgos abiertos** (`hallazgos/`), 5 Críticos, 3
    Altos, 8 Medios, 2 Bajos, 8 bloquean producción. Los cinco Críticos:
    `SESSION_SECRET` y la clave de plataforma con default en `auth.py`; la
    identidad del trabajador/empleador en cookie sin firmar; el alta nivel 1
    solo por CUIL; y **`eval` evadible en el motor de fórmulas**
    (`validador.py:333`, lo encontró bandit). pip-audit halló CVE en
    python-multipart/starlette/jinja2/python-dotenv. **Pendiente**: la
    pasada dinámica/destructiva (fuerza bruta, IDOR, carga, backups,
    perímetro) todavía NO se corrió. **Etapa 7 (clasificación) hecha con
    SDN** uno a uno: 3 Críticos, 4 Altos, 6 Medios, 4 Bajos; 1 aceptado
    (H-0011). **Bloque 4 arrancado**, primer lote de correcciones: H-0001
    Solucionado (SESSION_SECRET fail-closed), H-0006 Solucionado en demo/prod
    (cookies Secure+SameSite), H-0002 y H-0008 Parcial (default de plataforma
    eliminado; freno por IP en los cuatro logins) y **H-0004 Solucionado**
    (el Crítico de riesgo 25): la identidad del trabajador/empleador ahora va
    FIRMADA en el token de sesión (`auth.crear_sesion(..., ident=...)`,
    helpers `_cuil_seguro`/`_cuit_seguro`), no en la cookie plana. Bloquean
    producción: de 7 a **3**. Además **H-0005 Solucionado**: el motor de
    fórmulas (`validador._evaluar`) ya no usa `eval` —se parsea con `ast` y
    se recorre a mano (`_ev_nodo`), sin escape de sandbox posible—. El
    registro y la página `/entornos/xsanders` muestran el estado
    **Solucionado / Parcial / Pendiente / Aceptado** con aclaración por
    hallazgo. Además, lote de fixes chicos: **H-0007 Parcial** (cabeceras de
    seguridad —nosniff, X-Frame-Options, Referrer-Policy, CSP, HSTS en
    demo/prod—; CSP permisiva por el inline, endurecer con nonces pendiente),
    **H-0009 Solucionado** (PBKDF2 600k, luego bajado a 300k el 2026-11-05; formato versionado backward-compat) y
    **H-0013 Aceptado** (CUIL/CUIT es dato público). Estado: **5 Solucionado,
    3 Parcial, 8 Pendiente, 2 Aceptado; bloquean 3**. Trabajador 0.39.03,
    Admin 0.42.04, Plataforma 0.30.02. **Primera pasada dinámica hecha**
    (HTTP real, uvicorn local): AUT-02 confirmó H-0004 (verificado), IDS-01
    el freno de H-0008, y H-0018 sigue abierto. Lo que queda son piezas
    grandes: sub-sprint R1 (H-0002/H-0003/H-0016), perímetro INF-05 (H-0008,
    necesita dominio+Cloudflare), y lotes menores (H-0018, H-0014+H-0015,
    H-0010+H-0012), más carga (DIS-01/02) y repetir la dinámica contra Pruebas.

    **Sub-sprint R1 (SPRINT_R1.md) COMPLETO** (usuarios de plataforma
    nominales): login por usuario en `/plataforma` y `/entornos`, primer
    ingreso forzado (cambio de clave + carga de datos), gestión solo-superadmin
    con bitácora (`LogPlataforma`), y transición cerrada — el genérico
    20000000000 y el PIN quedaron apagados por defecto (reversibles con
    `LOGIN_GENERICO=1` / `PIN_ENTORNOS_HABILITADO=1` en emergencia). Dos
    superadmin sembrados por migración: snavello, arsantagati, **sin clave
    utilizable** (`clave_hash` vacío; la migración `a8c1e5d3b7f9` anula la
    sembrada que siga vigente en las bases ya desplegadas): la primera clave la
    pone otro superadmin desde `/plataforma/usuarios` o, si ninguno puede entrar,
    `clave_inicial_plataforma.py` (`DESPLIEGUE_RENDER.md`). Una sesión que ya
    estaba abierta no completa la cuenta si la clave dejó de valer: se cierra y
    vuelve al ingreso. **H-0002,
    H-0003 y H-0016 → Solucionado.** Plataforma 0.33.01. Estado del kit: 8
    Solucionado, 2 Parcial, 6 Pendiente, 2 Aceptado; bloquean 1 (H-0008,
    cierra con el perímetro INF-05).
    **Verificación del 2026-10-12** (`corridas/2026-10-12-2215-VERIFICACION.md`):
    re-corridos los tests de regresión, todo lo corregido pasó a
    `verificado`. Estado: 10 Solucionado, 5 Parcial, 4 Pendiente, 3
    Aceptado (22 hallazgos); bloquean 3: H-0019,
    H-0008 (perímetro) y H-0020 (regularizar la Demo). La solapa Seguridad
    ya no tiene "Cómo seguir": lo pendiente se lee en "Estado de resolución".
    **XSSK (plan acordado el 2026-12-01, rama `sprint/xssk`)**:
    [`PLAN_XSSK.md`](PLAN_XSSK.md) revisa el kit contra lo que cambió desde
    septiembre: vigilancia continua, ejes nuevos Perímetro (PER) y Cadena de
    suministro (CAD), catálogo de 31 a 87 tests. **Las diez decisiones K1 a
    K10 están respondidas** (sección 8 del plan): lo de red se corre desde la
    PC de SDN (K6); urgentes y kit en paralelo (K7); **los hallazgos abiertos
    no se escriben en este repositorio, que es público**: van a un
    repositorio privado aparte (`snavello/colm3na-seguridad`, ya creado), y acá
    queda una ficha mínima por hallazgo (K2); lo destructivo corre en local o en un Render
    descartable, **nunca en Pruebas ni en la Demo** (K3); la sigla nueva vale
    solo hacia adelante, nada existente se renombra (K1); plazos de
    corrección de 7, 30 y 90 días para Crítico, Alto y Medio (K5); PBKDF2 a
    300.000 queda como excepción aceptada con revisión antes del 2027-06-01
    (K8); todo el registro migra a Top 10:2025 y ASVS 5.0 conservando las
    referencias viejas (K9); las dependencias se corrigen en dos pasos (K10).
    **Hecho**: la comprobación en solo lectura de lo que no pide red (plan,
    sección 1.1); el paso 1 de K10 (formatos de imagen y pypdf); y **parte
    del bloque 2** (Plataforma 0.90.04): once ejes (`xsk/motor/registro.py`),
    catálogo de 87 tests, y los 31 tests y 23 hallazgos anteriores migrados
    (`owasp` es Top 10:2025 y `asvs` es ASVS 5.0, validados por el motor
    contra `xsk/motor/asvs_5.txt`; lo de antes queda en `owasp_2021` y
    `asvs_4`). Cada test declara su `entorno` (`codigo`, `local`,
    `descartable`, `pruebas`, `demo`) y **el motor rechaza un test
    destructivo en Pruebas o en la Demo**. H-0009 quedó aceptado. **Un test
    del catálogo dice qué se verifica y cómo, nunca qué está mal hoy en este
    sistema.** **Método y tablero** (Plataforma 0.91.01): once etapas (la
    10 es Vigilancia), plazo de corrección por nivel contado desde
    `plazos_desde` de `configuracion.md` (2026-12-01) o desde `encontrado`,
    lo más tarde; la marca `explotacion_activa` va primero en el ranking sin
    cambiar el riesgo; `salida: si` marca los tests que tienen que pasar para
    salir a producción; y la solapa Seguridad muestra **siete criterios de
    salida** (`xsk/motor/tablero.py`), el vencimiento de cada hallazgo y hace
    cuánto se corrió cada eje y se generó el mapa. `puede_salir` es los siete
    en cumple. El motor sigue puro: `hoy` le llega por parámetro. **Todo plan
    nuevo (`PLAN_*.md`) lleva una sección corta de seguridad**: rutas nuevas y
    su guardián, datos que toca, terceros, secretos y activo afectado.
    **Falta**: lo de red del bloque 0 (perímetro, DNS, Cloudflare, Render), la
    tarea diaria de vigilancia, el resto del bloque 1 y los bloques 3 a 6;
    ningún test nuevo se corrió todavía.
    **Fichas reservadas** (2026-12-02, Plataforma 0.92.01): un hallazgo con
    `reservado: si` lleva solo la cabecera mínima (id, eje, estado, probabilidad,
    daño, complejidad, fecha) y el cuerpo vacío; cuenta igual para riesgo, plazo
    y salida, y la solapa Seguridad lo muestra como «Hallazgo reservado» más su
    eje. `configuracion.md` con `registro_privado: si` y `reservado_desde` hace
    que el motor rechace todo hallazgo abierto, o nuevo y sin verificar, que no
    sea ficha reservada; al quedar verificado el detalle vuelve acá.
    `test_xsk_reservado.py` vigila el registro real (toda ficha reservada, ninguna con
    cuerpo ni claves de más). El detalle vive en `snavello/colm3na-seguridad`.
    **Primer lote de arreglos** (2026-12-02, Trabajador 0.64.03, Admin
    0.81.05, Plataforma 0.91.02), cinco controles que quedan como regla:
    (1) **ninguna llamada a la IA fuerza la herramienta**: `tool_choice` va
    siempre en `auto` y una respuesta sin herramienta, cortada o vacía es un
    error con su gasto registrado (`test_tool_choice.py` recorre el código con
    `ast`); (2) **las cookies llevan `Secure` y se manda HSTS en `pruebas`,
    `demo` y `prod`, y siempre que la app corra en Render** (variable `RENDER`),
    aunque `ENTORNO` falte: `entorno.cookies_seguras()`. El arnés de tests
    habla HTTP y por eso `conftest.py` y el hook de sesión ponen
    `COOKIES_HTTP_EN_PRUEBAS=1`, que solo vale en `pruebas` fuera de Render y
    **no se carga en Render**; quien levante la app a mano en `pruebas` por
    HTTP con un cliente que no sea navegador tiene que exportarla. Toda cookie
    pasa por `set_cookie_segura` (un test con `ast` lo vigila); (3) **guardar
    o quitar una clave del Laboratorio de modelos exige usuario nominal de
    plataforma** (el pase de la landing no alcanza) y queda en `LogPlataforma`
    sin el valor; (4) **todo archivo bajo `static/vendor/` y
    `static/chart.umd.min.js` figura en un `ORIGEN.md` con su SHA-256**
    (`test_vendoreados.py`, falla ante un archivo nuevo sin anotar); y (5) lo
    mismo para las skills y subagentes de terceros de `.claude/`
    (`test_skills_terceros.py`): actualizar una skill obliga a rehacer su tabla
    de huellas.
    **El permiso de consola del asistente lleva una lista de prohibiciones**
    (2026-12-02, decisión de SDN): `.claude/settings.json` conserva `allow:
    ["Bash"]` y suma `deny` para leer `.env`, forzar o borrar ramas, borrar por
    la API de GitHub y borrar carpetas fuera del proyecto. Es prevención de
    accidentes, no una barrera: una sesión a la que se le niega un comando no lo
    rodea, avisa. `test_config_asistente.py` falla si la lista pierde una
    familia. Las tres aceptaciones viejas tienen fecha de revisión: H-0011 el
    2027-02-01; H-0013 y H-0022 el 2027-06-01.
    **Comprobaciones de red del bloque 0** (2026-12-02): corridas desde la PC de
    SDN por una sesión de Code, solo lectura (perímetro, DNS, Render y GitHub;
    falta Cloudflare por API, que pide `CLOUDFLARE_API_TOKEN` de solo lectura en
    el `.env` de la PC). Las instrucciones, la corrida y la evidencia viven en el
    registro privado; acá quedaron cinco fichas reservadas nuevas (H-0039 a
    H-0043).

27. **Sala de mando: el esquema físico de la plataforma, vivo** (2026-09-21,
    rama `feature/esquema-fisico`): el boceto en papel de Sd llevado a una
    pantalla de venta y de operación. `GET /entornos/esquema` dibuja todos
    los componentes (desarrollo y entrega, Render, servicios externos,
    seguridad, observabilidad, documentación) con la franja de color de su
    zona, ficha al pasar el mouse, zoom al clic, tres recorridos con luz de
    neón (un recibo, un error, el camino de un cambio), pelotitas en las
    líneas y el halo del radar según el estado general. Los indicadores
    salen de la base del entorno (`esquema.py`), el semáforo de Grafana, el
    estado de cada entorno de su `/api/version`, el vencimiento más próximo
    de `observabilidad/config.json` y la seguridad del XSK; el JSON es
    `GET /api/entornos/esquema` y se refresca cada minuto. Catalogada en
    Recursos como el primer enlace del repositorio y, desde el mismo día,
    **pastilla por defecto de la pestaña Observabilidad de `/entornos`**
    (iframe a `?embebida=1`), junto a "Observación técnica" (Grafana,
    Sentry, avisos). La pestaña Actividad se sacó ese día. Los mockups de las tres
    direcciones (A sala de mando, B circuito, C colmena) están en
    `disenos/esquema-propuestas.html`, fuera de git. Detalle en HISTORIAL.md
    ("La Sala de mando"). **Queda**: cargar el gasto mensual (planes de
    Render y Claude), y decidir Telegram como canal de alertas y Cloudflare
    como perímetro (la página ya los dibuja como planeados). Desde el
    2026-09-22 la presenta además un **video de 20 s** ("Panel de Control", en
    Recursos), filmado cuadro por cuadro con reloj virtual; las fuentes para
    regenerarlo están en `disenos/video-panel-control/` (fuera de git, `LEEME.md`).

28. **Los datos personales del afiliado tienen un solo dueño** (2026-09-22,
    rama `fix/datos-personales-trabajador`): nombre, domicilio, teléfono y
    mail se mudaron de `Trabajador` (una fila por sindicato) a
    `CuentaTrabajador` (una por CUIL), con la fila de la persona creada desde
    el alta del padrón y sin clave. Migración `a7e3f90b5c21`, que consolida
    lo que ya diverge: el domicilio como bloque desde el empadronamiento más
    completo, y nombre/teléfono/mail cada uno con su primer valor no vacío.
    En el mismo bloque, **el registro pasó a pedir los mismos campos que el
    perfil** y se arregló la **carga de foto de perfil**, rota desde el
    2026-09-20 porque la CSP de XSK no listaba `blob:`. Ver las dos
    decisiones nuevas en "Decisiones tomadas" y el detalle en HISTORIAL.md
    ("Una persona, un domicilio").

29. **La portada del afiliado, esquema "Tablero"** (2026-09-23, rama
    `feature/portada-tablero`): `/app/inicio` deja la tira vertical de
    tarjetas cuadradas. El problema era de una línea -- `.pad` sin ancho
    máximo, así que en un monitor cada tarjeta medía ~600px con un título de
    13px adentro. Ahora tope de 1320px y dos columnas (acción a la
    izquierda, novedades y beneficios a la derecha), accesos horizontales
    con el título en 19px, y la tarjeta principal con **números reales**
    (`db.resumen_recibos_trabajador`: cuántos verificó este año y cómo salió
    el último). La noticia **conserva su foto** (62px, filo de acento en la
    más nueva) y el carrusel de beneficios se rehízo con velo, chip de
    rubro, barra de tiempo, zoom lento, arrastre y pausa al pasar el mouse.
    Profundidad nueva sin ningún color nuevo (manchas de luz con el primario
    y el acento del sindicato, retícula de colmena, trama diagonal). Las dos
    variantes, oscura y clara. El mismo día se llevó a **las cuatro
    portadas**: el CSS se mudó al bloque "Portadas v2" de `marca.css` con
    todas las clases prefijadas **`pt-`** (`.fila`, `.filas`, `.pastilla`,
    `.mini`, `.txt` y `.nov` ya existen en otras pantallas y esa hoja la
    carga casi toda la app), con `.pt-tres` para las portadas sin riel
    (sindicato y plataforma, que tienen muchos accesos). El **sindicato
    estrena el círculo de perfil** del afiliado, de lectura, con la foto
    tomada de `CuentaTrabajador` por CUIL. Detalle en HISTORIAL.md.

30. **Reportes unificados + cláusula de confidencialidad** (2026-09-24,
    rama `feature/reportes-unificados`): Reportes y Cotizantes pasan a ser
    una sola pestaña "Reportes" sobre `ReciboVerificado` (todos los recibos
    verificados), paginada en el servidor (`/admin/reportes/lista`), sin las
    columnas "estado" ni "reforma" y con tilde verde/rojo de diferencias.
    Los no enviados salen anonimizados (sin nombre, CUIL ni empresa), y solo
    si plataforma marcó en la ficha del sindicato la **cláusula de
    confidencialidad**, que exige el **contrato firmado** subido (bytes en
    la base, lo baja solo plataforma). Migración `c9e4a2f7b815` (columnas +
    permiso `cotizantes` → `reportes`). Tests: `test_reportes_unificados.py`.
    Sigue en el próximo sprint: términos y condiciones del afiliado en el
    primer uso. Admin 0.45.01, Plataforma 0.37.01.

31. **CUIL/CUIT con módulo 11** (2026-10-10, PR #84, **en Pruebas y
    regularizado; falta la Demo**, que va con la próxima promoción; plan
    `PLAN_CUIT_MOD11.md`, primera medida para las observaciones de XSK —
    la siguiente es el alta de usuarios, H-0017). `cuit.py` como única
    implementación; las puertas de alta exigen el verificador y el
    navegador avisa antes (`static/cuit.js`); los accesos de la demo pasaron
    a números válidos (`identificadores_demo.py`, `CLAUDE.md` → Accesos);
    `regularizar_cuit.py` convierte las bases ya cargadas (diagnóstico →
    planilla → ensayo → `--si` con backup), con tabla de traza
    `CambioIdentificador` (migración `b6d3f1a8c902`). **Al desplegar en
    cada entorno hay que correrla** (`DESPLIEGUE_RENDER.md`, "Regularizar
    CUIL/CUIT"): hasta entonces los accesos nuevos de la demo no existen en
    esa base. **Pruebas, hecho el 2026-10-10**: corrida como Job de Render
    dentro del servicio (desde un contenedor en la nube no hay red al
    puerto de Postgres; el Job usa la base y las variables del propio
    servicio), con la exportación de Render y la recuperación a un momento
    puntual como respaldo (el disco de un Job se borra al terminar). 22
    números convertidos y 4 que no tenían corrección eliminados o vaciados
    con autorización de SDN; el diagnóstico quedó en 0 manuales y 0 demo. Hecho por un equipo de agentes (3 de desarrollo, 2 de QA y un
    revisor) con QA sobre una copia de la base como estaba Pruebas. XSK:
    test IDS-06, H-0020 (este) y H-0021 (abierto, encontrado de paso).
    Trabajador 0.44.01, Admin 0.47.01, Plataforma 0.43.01.

32. **Registro confirmado por mail, niveles de fiabilidad y recuperación de
    clave** (2026-10-11, PR #93, plan `PLAN_REGISTRO.md`; cierra H-0017, R2 y
    R3). Hecho por un equipo de agentes (7 de desarrollo, 5 de QA, en olas,
    coordinados por Code): `correo.py` (Resend) y `captcha.py` (Turnstile),
    freno por IP y captcha en los registros, modelo (niveles, tres mails,
    política por sindicato, tabla `CodigoVerificacion`, migración
    `f2d3d0bcf179` con backfill), registro en tres pasos para trabajador y
    empresa, nivel 3 en `/api/leer`, columna y botones en Trabajadores y
    Empleadores, interruptor en la ficha del sindicato, recuperación
    autoservicio, clave temporal con cambio obligatorio, aviso y confirmación
    de mail a las cuentas viejas. El QA encontró y se cerró antes del merge:
    el mail del padrón era la misma columna que edita la persona (→
    `mail_padron`), el nivel 3 se falsificaba por `/api/validar` (→ `/api/leer`),
    un admin tomaba cuentas de otro sindicato dándolas de alta en su padrón
    (→ `padron_responde_por`), intentos de código que no se persistían y una
    carrera entre dos intentos (→ commit interno y `FOR UPDATE`). **Canal de
    mail y captcha APAGADOS hasta configurar** Cloudflare, Resend y las cuatro
    variables en Render (`DESPLIEGUE_RENDER.md`): mientras tanto el registro
    nace nivel 1 visible. Trabajador 0.45.01, Admin 0.49.01, Plataforma 0.43.03.

33. **Herramientas en `/entornos` y la Calculadora bancaria** (2026-10-13,
    Plataforma 0.44.01): pestaña nueva para los asistentes de la
    implementación, que no van en las apps de sindicato ni de trabajador. La
    primera calcula el recibo bancario que corresponde (tres ramas,
    conformado, adicionales, ROE, aportes con tope, cuota), lo compara con un
    recibo real cargado a mano y guarda casos para revisar (tabla
    `CasoHerramienta`, migración `a3c7e91d4b26`). Ver "Herramientas".
    El mismo día sumó la lectura del recibo real con IA (Plataforma 0.45.01).

34. **Asistente de trámites como Herramienta de `/entornos`** (2026-10-16,
    Plataforma 0.49.01, `PLAN_ASISTENTE_TRAMITES.md` D1–D10): del relato del
    sindicato al circuito por actor, la instrucción, la vista previa y el JSON
    importable, con la IA que propone (cuarto uso de IA, elegible desde
    `/plataforma`) y el motor puro que decide, casos guardados y el inventario
    de brechas (lo que los sindicatos piden y Colm3na no tiene). Ver
    "Herramientas". El importador del JSON queda para después de probar con
    trámites reales de La Bancaria. El mismo día se acordó el plan de Listas
    y validaciones por función (`PLAN_LISTAS_VALIDACIONES.md`, PR #127).
    **Segunda vuelta HECHA el 2026-10-28** (Plataforma 0.59.01,
    `PLAN_ASISTENTE_TRAMITES_V2.md`): hoja de trabajo clara con varios
    trámites a la vez, sin cuestionario (dudas con opciones o texto), el
    veredicto de seis puntos con la complejidad del desarrollo, y el
    **importador** que crea el tipo de trámite como borrador en el sindicato
    elegido. Ver "Herramientas".

35. **Listas del sindicato** (2026-10-16, Admin 0.54.01, bloque 1 de
    `PLAN_LISTAS_VALIDACIONES.md`): pestaña Listas propia de `/admin` con
    permiso `listas`, plantillas tipadas sobre una tabla genérica, carga por
    CSV con ensayo y reemplazo entero, alcance por seccional. Ver "Listas del
    sindicato". **Bloque 2 HECHO** el mismo día (Admin 0.54.02, Trabajador
    0.45.07): `Trabajador.fecha_afiliacion` (la carga solo el sindicato) y
    `CuentaTrabajador.fecha_nacimiento` (de la persona) en las cinco puertas
    del padrón, con la fecha ilegible rechazada en cada una (HISTORIAL, "Las
    dos fechas del padrón"). **Bloque 3 HECHO** (Admin 0.55.01, Trabajador
    0.46.01): fuente `funcion` (lista o padrón, fórmula con nombres
    cerrados), requisitos para iniciar y campo `calculado`, con el banco de
    pruebas contra un afiliado real (HISTORIAL, "Validaciones por función en
    Trámites"). **Bloque 4 HECHO** (Trabajador 0.46.02): requisitos al abrir
    el formulario y validación en vivo contra el servidor con tope de diez
    intentos (HISTORIAL, "Validación en vivo y requisitos al abrir").
    **Bloque 5 HECHO, plan COMPLETO** (Plataforma 0.49.02): el asistente
    dejó de marcar `lista` y `requisitos` como brechas (exporta la
    validación y los requisitos reales) y `duplicados` quedó solo para
    «por familiar o por período» (HISTORIAL, "Cierre de Listas y
    validaciones").

36. **Una clave por persona en el panel** (2026-10-17, Admin 0.56.01,
    Plataforma 0.50.01): `CuentaPanel` con la clave por CUIL, selector de
    sindicato después del login, "Cambiar de sindicato" en la portada, alta
    que no pisa la clave de quien ya trabaja en otro sindicato, y en
    `/plataforma` la lista general "Usuarios de los paneles". Migración
    `b8d2f6a4c1e9`: si una persona tenía claves distintas, queda la de su fila
    activa más vieja. Ver la decisión en "Decisiones tomadas".
    **Cerrado el 2026-11-06** (Admin 0.79.01, Plataforma 0.65.11): el panel
    obliga a cambiar la clave inicial en el primer ingreso, la persona cambia
    la suya desde «Tu cuenta» y el Super Admin del sindicato restablece la de
    su gente — ver "Alta de administradores y clave inicial".

37. **El alta de usuario consulta el padrón y el padrón ofrece dar usuario**
    (2026-10-17, Admin 0.57.01): al salir del campo CUIL en Áreas y Usuarios,
    `GET /admin/usuario/padron` dice si la persona está en el padrón de este
    sindicato (y completa nombre y seccional), si ya es usuario y si ya tiene
    clave del panel por otro sindicato (la inicial no se pide). En
    Trabajadores, "Dar usuario del panel" abre el alta con todo puesto. Las
    dos pestañas siguen separadas a propósito (padrón ≠ equipo del gremio).
    **Auditoría del alcance del Admin de Seccional hecha con datos** el mismo
    día: la mitad del panel recorta (Trámites, Notificaciones, Reportes,
    Encuestas, Listas, Seccionales, Usuarios) y la otra mitad no
    (Trabajadores lista todo el padrón y da de alta en otra seccional; edita
    y borra noticias y beneficios ajenos; crea, edita y borra formularios
    globales; el Panel Sindical muestra todo el sindicato). Plan de
    corrección por bloques, sin migraciones, en
    [`PLAN_ALCANCE_SECCIONAL.md`](PLAN_ALCANCE_SECCIONAL.md), aprobado por
    SDN el mismo día con las dos decisiones: Empleadores (a) el admin local
    no los ve; catálogo (a) solo lectura para el admin local.
    **Bloques 0, 1 y 2 HECHOS** (Admin 0.58.01): la red
    `test_alcance_seccional_panel.py` (toda ruta `/admin/*` clasificada por
    su relación con la seccional, fail-closed), el padrón recortado en la
    consulta (`db.padron_del_sindicato(s, sid, alcance)`), alta y carga
    masiva solo en la propia seccional (`_seccional_en_alcance`; vacía = la
    suya, otra = 403 u omitida con aviso), y Noticias y Beneficios: el local
    ve las suyas y las globales, no las de otra, y edita o borra solo las
    que caen enteras en su alcance (`db.publicacion_en_alcance`,
    `_exigir_alcance_publicacion`, marca `propia` en la fila).
    **Bloques 3 y 5 HECHOS** (Admin 0.59.01): formularios de trámite (un
    acotado crea solo de su seccional, vacía = la suya; ve los globales pero
    no los edita ni borra: `_exigir_alcance_seccional` también con `None`,
    `tipos_tramite_del_sindicato(..., alcance)` con marca `propio`);
    Empleadores fuera para quien está acotado (`permisos.SECCIONES_EMPLEADORES`
    descontadas en `db.permisos_efectivos`, también para un usuario de área
    de una seccional sin `ve_todas`); catálogo en solo lectura (todo POST de
    `permisos.SECCIONES_CATALOGO` rechazado en `_exigir_permiso_de_ruta` si
    `db.es_acotado`, banner y acciones ocultas en los cuatro paneles).
    **Bloque 4 HECHO** (Admin 0.60.01): el Panel Sindical, v1 y v2, impone
    el alcance en un solo lugar (`dashboard.imponer_alcance` desde
    `main._filtros_dashboard`: lo pedido ∩ el alcance, vacío = sin filas),
    el mapa ignora el filtro elegido pero no el impuesto, el catálogo de
    filtros y el buscador de afiliados no ofrecen las otras seccionales, los
    cuatro detalles del modal "Ver" devuelven 404 fuera del alcance y el
    Asistente pasa por el mismo `imponer_alcance`. **Bloque 6 HECHO, plan
    COMPLETO**: la auditoría repetida contra el lote está en
    `docs/chat/2026-10-17-auditoria-alcance.md` (padrón 100 → 20, Panel
    5.000 → 1.180 recibos, filtros y mapa 6 → 1, todas las escrituras
    ajenas bloqueadas, el general sin cambios).
    **Bloque 7 HECHO** (misma tarde, Admin 0.60.02): SDN entró en Pruebas
    con el admin de Lomas de Zamora y lo vio ELEGIR las otras seccionales
    como destino. La auditoría medía lo que el servidor acepta, no lo que
    la pantalla ofrece. Regla 8 del plan: **la pantalla no ofrece lo que el
    servidor va a descartar** (todo selector de seccional dibuja
    `seccionales_visibles`; con una sola, texto fijo "Va a tu seccional").
    Y un agujero real de servidor: la noticia que anuncia una encuesta
    salía sin destino (a todas); ahora hereda la seccional de la encuesta.
    Tests `test_alcance_seccional_pantalla.py` (recorre TODOS los bloques
    de casillas del HTML del acotado, fail-closed). Hecho por dos
    desarrolladores y dos QA independientes (código y robot Playwright
    contra la demo local), con aprobación final de Code.

38. **Dos modelos de diseño que se cambian a gusto** (2026-10-23,
    [`PLAN_TEMAS.md`](PLAN_TEMAS.md), cierre del concurso de diseño de diez
    rondas): `laguna` (el 162, por defecto) y `noticiero` (el 147). **Bloque 1
    HECHO** (Trabajador 0.48.01, Admin 0.66.01): `temas.py` (catálogo y
    resolución, puro), `CuentaTrabajador.tema` / `CuentaPanel.tema` (la
    elección de la persona, en la cuenta), `Sindicato.tema_afiliados` /
    `tema_panel` / `paleta_tema`, migración `d4a8e2f6b1c3`,
    `db.apariencia_de`, `POST /api/apariencia` y `POST /admin/apariencia/mia`,
    y las cuatro páginas marcadas con `data-tema` / `data-paleta` (todavía sin
    cambio visual). Tests: `test_temas.py`. **Bloque 2 HECHO** (Plataforma
    0.53.01): `fotos_tema.py` normaliza toda foto al subirla (gris, niveles
    con 2% de recorte, brillo medio 0,46, lado largo 1.600 px, webp; rechaza
    lo ilegible, lo de más de 8 MB y lo de menos de 600 px), tabla `FotoTema`
    y `Sindicato.fotos_portada` (migración `e5b9f3a7c2d4`), rutas de
    plataforma `/plataforma/fotos-tema` (listar, subir, editar, borrar) y
    `GET /foto-tema/{id}` (pública si está publicada, como el logo). Tests:
    `test_fotos_tema.py`. **Bloque 3 HECHO**, las pantallas de Apariencia:
    en "Tu perfil" del afiliado (elige Laguna o Noticiero; la paleta se lee),
    la pestaña **Apariencia** del panel, solo Super Admin (`POST
    /admin/apariencia`, clasificada como `SECCION_SUPER_ADMIN`: modelo por
    defecto de afiliados y operadores, paleta con la **prueba de lectura**
    `temas.prueba_de_lectura` —contraste WCAG de las combinaciones que usan
    los modelos; avisa y el modelo corrige el tono, no bloquea— y foto de
    portada por modelo), "Tu modelo" en "Tu cuenta" de la portada del panel
    para cualquier operador, y la pestaña **Fotos** de `/plataforma` (subir,
    original → normalizada, punto de interés, publicar, para qué
    sindicatos). Tests: `test_apariencia_afiliado.py`,
    `test_apariencia_panel.py`, `test_biblioteca_fotos_pantalla.py`.
    **Modelo Laguna en las cuatro pantallas HECHO** (Trabajador 0.49.01, Admin
    0.67.01): una hoja por pantalla en `static/temas/` (`laguna-portada.css`,
    `laguna-app.css`, `laguna-panel-portada.css`, `laguna-panel.css`), todo
    bajo `html[data-tema="laguna"]`, paleta del modelo y `[data-paleta=
    "sindicato"]` derivada de `--marca-*`, cargada con sello solo para ese
    modelo. Pautas comunes en las plantillas (valen para los dos modelos):
    portada del afiliado sin diferencias ni faltantes, recibo con menos peso,
    la última noticia como nota de tapa, accesos y tira de /app en el orden
    acordado, Inicio fuera de las portadas y Salir flotando con rótulo junto a
    Inicio (en la portada del afiliado Salir va arriba y quieto, no flota: SDN 2026-10-25), importes en formato argentino (`peso()` de /app), y el panel con
    **riel lateral** (la misma `nav.nav-strip`, solo CSS). Tipografías nuevas
    vendoreadas: Manrope, Anton y Archivo (`static/fonts/licencias/`). Tests
    `test_tema_laguna_*.py`. **Modelo Noticiero en las cuatro pantallas
    HECHO** (Trabajador 0.50.01, Admin 0.68.01): `noticiero-portada.css`,
    `noticiero-app.css`, `noticiero-panel-portada.css` y `noticiero-panel.css`;
    las plantillas cargan `temas/<modelo>-<pantalla>.css` genérico, solo si el
    archivo existe. Tests `test_tema_noticiero_*.py`. **Prueba de lectura en
    la ficha del sindicato de `/plataforma`** (Plataforma 0.54.01,
    `GET /plataforma/prueba-lectura`, misma `temas.prueba_de_lectura`): los
    tres gremios de la demo tienen avisos. Riesgos conocidos: en Noticiero el
    logo de Colm3na se cambia con `content:url()` (en Firefox puede quedar el
    de fondo oscuro), y varias reglas pisan con `!important` estilos en línea
    del JS. Narrativa en HISTORIAL.md, "Dos modelos de diseño". Sigue: el
    bloque 7 (control de contraste en el alta del sindicato) y mirarlo con
    datos reales de trámites y recibos. **Bloque 7 HECHO** (Trabajador 0.50.02,
    Admin 0.68.02, Plataforma 0.55.01): `temas.paleta_legible` calcula una
    sola vez los colores corregidos (texto sobre el acento, acento como texto,
    primario y base como fondo, base como tinta) y las cuatro plantillas los
    vuelcan con `templates/_paleta_legible.html`; las hojas dejaron de
    corregir por su cuenta (`oklch(from…)`, luminancias en Jinja). La prueba
    de lectura muestra el color original y el corregido. Medido con un
    auditor de contraste sobre las 52 vistas: una paleta adversaria pasó de
    98 (Laguna) y 332 (Noticiero) textos ilegibles a 0. Tests
    `test_paleta_legible.py`. De paso: "Editar" sindicato en `/plataforma`
    estaba roto desde Plataforma 0.54.01 (el código de la prueba de lectura
    quedó dentro de un `<script src>`).

39. **Tu día en la portada del afiliado** (2026-10-24, Trabajador 0.52.01,
    Admin 0.70.01; reemplaza a "Datos útiles", que se borró): hora y clima de
    la localidad siempre, y un rubro que rota (efemérides, dólar oficial,
    curiosos, ciencia, salud, entretenimiento, consumidor) con hoja de detalle
    y fuente. Decisiones de SDN: **clima de MET Norway** (atribución CC BY 4.0
    en la hoja), **sin feriados**, **solo el dólar oficial del BCRA**, el
    **cumpleaños es una animación de 8 s que la persona ve una sola vez**
    (`CuentaTrabajador.cumple_visto`) y las **alertas del SMN apagadas**
    (`alerta: null`). Módulo `tu_dia` **prendido por defecto** (en
    `MODULOS_INICIALES`; las migraciones `f6c1a8d3e2b7` y `a9d4e7c2f1b8` lo
    prendieron en los existentes); rubros, política e intervalo los elige el
    Super Admin en Apariencia, donde el bloque se ve SIEMPRE: apagado, dice
    que lo prende Colm3na (SDN: un módulo que no aparece no se adivina). Las coordenadas nunca llegan al
    navegador y un tercero caído no da 500. **Falta revisar el contenido**
    (todo `revisado: false`). Detalle en HISTORIAL.md, "Tu día en la portada
    del afiliado".

40. **Laboratorio de modelos** (2026-10-29, Plataforma 0.60.01, pedido de
    SDN: diversificar la API de recibos solo en un módulo de prueba aislado):
    herramienta de `/entornos` que replica el banco de pruebas y lo abre a
    otros proveedores (Kimi K3 / K3.1 Pro de Moonshot, Qwen 3.8 de Alibaba
    y, desde el mismo día, GPT-6.x de OpenAI) por formato OpenAI, con el mismo prompt, tapado antes de mandar, ensayos
    guardados sin identidad, resumen por modelo y CSV. Ver "Herramientas" y
    `docs/LABORATORIO_MODELOS.md` (paso a paso de las claves y comparativa).
    **OpenAI (GPT-6.x) sumado el mismo día** (Plataforma 0.63.01). **Queda
    de SDN**: cargar `DASHSCOPE_API_KEY` y `MOONSHOT_API_KEY` en
    Pruebas y correr el primer lote de ensayos.

41. **Las fotos de los modelos, también en color** (2026-10-29, Trabajador
    0.56.01, Admin 0.76.01, Plataforma 0.64.01; pedido de los sindicatos):
    la biblioteca guarda de cada foto la normalizada (gris, como siempre) y
    la **original en color** (`FotoTema.datos_color`, mismo tamaño,
    migración `b7c9d1e3f5a2`; `GET /foto-tema/{id}/color`). El Super Admin
    elige en Apariencia, por modelo, cuánto color mostrar
    (`fotos_tema.SATURACIONES`: Normalizada / 25 / 50 / 75 % / Full color,
    `Sindicato.saturacion_fotos`): la portada funde la de color sobre la
    normalizada con esa opacidad (clase `foto-color`, `--foto-sat`), en las
    tres portadas y los dos modelos. Una foto de antes no tiene color
    (chip «Solo en gris» en `/plataforma`): se muestra normalizada hasta
    que plataforma la reponga con «Volver a subir el archivo» (`POST
    /plataforma/fotos-tema/{id}/archivo`, conserva id, foco y publicación).
    Detalle en HISTORIAL.md, "Las fotos de los modelos, también en color".
    **Lo mismo para las fotos de Noticias y Beneficios** (misma tarde,
    Trabajador 0.57.01, Admin 0.77.01): la normalizada se guarda al lado
    de la de color (`Noticia.imagen1_norm`/`imagen2_norm`,
    `Beneficio.imagen_norm`, migración `c8d0e2f4a6b3`; al subir y, en las
    de antes, la primera vez que se pide: `db.imagen_normalizada`),
    rutas `/noticia-imagen/{id}/{n}/normalizada` y
    `/beneficio-imagen/{id}/normalizada`, y un segundo selector por modelo
    en Apariencia (`Sindicato.saturacion_publicaciones`) que rige la nota
    de tapa y el carrusel de la portada; al abrir la noticia o el
    beneficio, la foto va siempre tal cual se subió. HISTORIAL.md, "Las
    fotos de noticias y beneficios, en gris o en color".

42. **Rendimiento y exactitud del lote de La Bancaria** (2026-11-05,
    Trabajador 0.58.08, Admin 0.77.06, Plataforma 0.65.06): el cuello con 200
    lectores no era la máquina sino los bytes que la base mandaba a cada
    pantalla; corregido en los PR #203 a #206 (listas sin imágenes, columnas
    de bytes diferidas, adjuntos preguntados por su largo, PBKDF2 a 300.000).
    **Veredicto de carga**: el arranque real (web 4c-8g × 2, base 4c-16g,
    ≈ US$ 550/mes de lista) aprobó ráfagas (lectores p95 299 ms, 0 de 503) y
    el día de cobro de 400 (p95 470 ms, 0 % de falla), todo con
    `MOCK_EXTRACTOR`; el cambio de plan en caliente no se prueba (SDN). **Con
    IA real**, 600 recibos: Sonnet 5.5 399/400 lecturas exactas y 395/400 con
    el veredicto esperado (US$ 0,0231 por recibo, 0,0178 con caché); Haiku
    5.5 196/200 y 194/200 (US$ 0,00137), sin ser más rápido. **Los «no
    esperados» son configuración de Pruebas** (tolerancia $ 5.000 en vez de $ 1
    y tope SS de 2026-03 mal cargado), no la app: corregido en el PR #211 (base
    de Pruebas, aviso de tolerancia > $ 100 en Reglas y chequeo de topes en
    `chequeo.py`); y el caso 6 (descuentos en positivo
    fuera de su sección) sí era de la app: corregido en el PR #212. **Estado de Pruebas**: web 0.5c-512mb × 1,
    base 0.1c-256mb, `MOCK_EXTRACTOR=0`, `EXTRACTOR_CACHE=1`, modelo de recibos
    Sonnet 5.5. Detalle en HISTORIAL.md, «Rendimiento con el lote de La
    Bancaria», y Tests 20 a 28 de `/entornos`; plan en
    `PLAN_PRUEBAS_BANCARIA.md`.

43. **Topes de imágenes** (2026-11-05, Trabajador 0.58.09, Admin 0.77.07,
    Plataforma 0.65.07, PR #216 y #217 (falso positivo de SVG); pedido de SDN: «ningún logo necesita ser tan
    grande», el de La Bancaria pesaba 996 KB): toda imagen se achica en el servidor
    al subirla (`imagenes.py`, perfiles por tipo, webp), con tope de 40 Mpx contra la
    bomba de píxeles y rechazo de SVG con script, ambos hallazgos del QA. Lo ya
    guardado se achica con `achicar_imagenes.py` (PR #215, merge 70a9452, con ensayo y `--si`; en
    Pruebas ya corrida: 13,14 MB en 75 imágenes a 5,75 MB, el logo de La
    Bancaria de 996 KB a 28 KB; en la Demo corrida el 2026-12-02).
    Detalle en HISTORIAL.md, «Toda imagen se achica al subirla: topes por tipo».

44. **Las fotos de portada las sube el sindicato** (2026-11-06, Admin 0.78.01,
    Plataforma 0.65.10, rama `fix/fotos-admin`): en `/admin` → Apariencia, el
    Super Admin sube (por modelo), ve normalizada y en color, fija el punto de
    interés, edita la descripción, vuelve a subir el archivo y borra sus
    fotos propias (`/admin/apariencia/fotos*`, JSON, `static/fotos_propias.js`),
    y las elige con el selector de siempre. `FotoTema.sindicato_id`
    (migración `a9c2e4f6b8d1`). La pestaña Fotos de `/plataforma` queda como
    biblioteca global opcional. Ver la decisión en «Decisiones tomadas».

45. **Alta de administradores y clave inicial** (2026-11-06, Admin 0.79.01,
    Plataforma 0.65.11; pedido de SDN: «dónde se dan de alta los
    administradores y cómo ingresa la clave»): documentado en "Alta de
    administradores y clave inicial" (quién da de alta a quién, la clave
    inicial transitoria que se pasa por fuera de la app) y construido lo que
    faltaba: el login del panel no abre la sesión con una clave transitoria y
    lleva a «Elegí tu clave» (`/admin/cambiar-clave`), «Cambiar mi clave» en
    Tu cuenta (`/admin/cuenta/clave`) y «Restablecer clave» del Super Admin
    sobre su gente (`/admin/usuario/restablecer-clave`). La columna
    `CuentaPanel.debe_cambiar_clave` ya existía; la migración de datos
    `b2d4f6a8c0e2` la pone en False en TODAS las cuentas existentes al
    desplegar (estaba en True desde cada alta y nadie la leía: sin eso, toda
    cuenta de Pruebas y Demo hubiera tenido que elegir clave sin aviso). La
    obligación corre solo para las altas y los reseteos nuevos. Tests:
    `test_admin_clave_inicial.py`. HISTORIAL.md, «Alta de administradores y
    clave inicial».

46. **Tu día: artículos con fuente y la trivia diaria** (2026-11-10,
    Trabajador 0.60.01, Admin 0.80.03; pedido de SDN): la hoja de cada ítem es
    un artículo corto (título, 3 o 4 párrafos, enlace a la fuente) en TODOS los
    rubros, dólar y clima incluidos; Entretenimiento es una trivia de diez
    preguntas con puntaje 0-10, comentario elogioso creciente desde 5 y aliento
    por debajo, repaso al final y avance guardado por día en el navegador. El
    kit se renueva solo con la fecha de Buenos Aires (`tu_dia.trivia_del_dia`,
    determinista por tanda de `len(banco) // 10` días sin repetir; sin tarea
    programada). Banco de 210 preguntas y 617 artículos escritos por 16 agentes
    en paralelo: **todo sigue `revisado: false`** y las urls son portadas
    institucionales sin abrir (los datos a confirmar están listados en
    HISTORIAL.md, «Tu día: artículos con fuente y la trivia diaria»).

47. **Verificación de identidad, herramienta de `/entornos`** (2026-11-11,
    Plataforma 0.66.01; pedido de SDN: probar internamente el flujo selfie + foto
    del DNI antes de llevarlo a la app del afiliado o a un tag de delegado).
    `identidad.py` (motor, intermediario **Didit**, una sola cuenta de Colm3na)
    corre en orden y corta apenas un paso rechaza, para no gastar: chequeos
    locales (CUIL con módulo 11, DNI = dígitos del CUIL, género vs prefijo) →
    documento (lectura + autenticidad) → prueba de vida → selfie contra el
    retrato → RENAPER. Veredicto aprobable / revisar / rechazar (aprobable NO es
    aprobado: pasa a la mesa del sindicato). **Ninguna imagen se guarda y el caso
    (`CasoHerramienta`, herramienta `identidad`) no lleva CUIL, nombre ni DNI.**
    La pantalla es el recorrido del afiliado (0.66.02): datos → **selfie con la
    cámara en vivo** (óvalo guía, consejos de luz, nitidez y movimiento, sin subir
    una foto vieja) → **DNI con cámara guiada o archivo** (imagen o PDF) → dorso
    opcional → revisar. Un fotograma negro se rechaza; la selfie se muestra en
    espejo pero se envía sin invertir.
    Sin paso de revisión: el último paso verifica directo y la espera es el **aro
    con reloj y fases del análisis de recibo**, que termina en un tilde verde, una
    X roja (o «!» ámbar si pide revisión) dentro del mismo aro, a la vista sin
    bajar; los cuatro pasos van en una sola línea para que la foto entre sin
    scroll en el celular (0.66.04).
    Tope de intentos pagos por persona y hora. Un error de red o de saldo no es
    un rechazo de la persona. La aprobación del sindicato como compuerta
    obligatoria NO rige la regla de «ningún nivel esconde nada» (SDN, 2026-11-11).
    Pendiente: probar con la key real (puntaje del face-match con
    `save_api_request=false`, valores de género), elegir proveedor definitivo
    (comparar con otro) y decidir quién paga la verificación. Ver
    `test_identidad.py` y `test_identidad_rutas.py`.

48. **Fiesta SUPARA: entradas de un evento masivo con MercadoPago** (2026-11-12,
    Plataforma 0.67.01, `PLAN_FIESTA.md`; pedido de SDN: un trabajo chico y
    gratuito para un sindicato, aparte de Colm3na, como puerta de entrada). Dos
    apps en Herramientas de `/entornos` (404 en demo): la del **afiliado**
    (`/fiesta`: entra con legajo + DNI contra el padrón que cargó el sindicato,
    reserva hasta el tope por persona, paga por Checkout Pro y ve el pago
    reflejado al volver; la entrada es un ticket de espectáculo con filigrana,
    talón y QR firmado y efímero que se habilita `horas_antes` del evento) y la
    del **sindicato** (`/fiesta/sindicato`, usuario y clave propios con roles
    `admin` y `puerta`: panel con contadores y reservas, padrón por CSV con
    ensayo, cortesías «Invitado Especial» con enlace, configuración del evento y
    foto de fondo, operadores, y la **Puerta**: escáner con la cámara y jsQR
    vendoreado o texto pegado, resultado en verde/ámbar/rojo, ingreso parcial e
    **ingreso con documento** para quien perdió el teléfono). El sindicato no
    maneja dinero: la plata va de MercadoPago a su cuenta con sus credenciales.
    Reglas que importan: cupo general y tope por afiliado se descuentan en la
    misma transacción con `FOR UPDATE`; el vencimiento (lo elige el sindicato)
    es perezoso y devuelve cupo; el webhook se valida con `x-signature` y falla
    cerrado, un pago con monto distinto no marca pagada, el mismo `payment_id`
    no se procesa dos veces, y un pago aprobado sobre una reserva vencida se
    toma igual y queda `sobrecupo` (D9). Con `MP_MOCK=1` el checkout es
    simulado por el mismo camino que el webhook. Diseño «de gala» todo en
    tokens `--f-*` (`static/fiesta/fiesta.css`): SDN elige un modelo del
    catálogo XSD y se cambia esa hoja. Hecho por tres desarrolladores y dos QA
    (Sonnet 5.5) en paralelo. Tests `test_fiesta.py`, `test_mercadopago.py`,
    `test_fiesta_pantallas.py`, robot `e2e/test_robot_fiesta.py`. **Queda de
    SDN**: crear la aplicación en MercadoPago y cargar `MP_ACCESS_TOKEN` y
    `MP_WEBHOOK_SECRET` de prueba en Pruebas; probar la cámara en un teléfono.

49. **Documento integrador** (2026-11-12, Plataforma 0.68.02; pedido de SDN): para
    quien se suma al equipo y para funcionarios de los sindicatos. Ocho capítulos
    (ecosistema; actores y módulos; ventajas; mapa de las apps y `/entornos`;
    descripción funcional con énfasis en recibos y trámites; modelo técnico;
    seguridad y auditabilidad; implementación) más glosario, 32 diagramas y 74
    capturas reales de la app con los datos sintéticos de la demo, todo contrastado
    contra el código. HTML autocontenido, claro e imprimible (~118 páginas A4), en
    Recursos de `/entornos`. Fuentes en `docs/integrador/`. **Respuestas de SDN
    (2026-11-13, Plataforma 0.68.03)**: queda una sola versión larga (~116 páginas),
    sin PDF; las notificaciones se presentan como **domicilio electrónico** (llegan
    y queda registrado si se leyeron y cuándo); La Bancaria, en preparación con un
    plan de referencia de ~13 semanas, sin más detalles por ahora; **el dominio en
    Cloudflare y el correo de Resend están configurados**, en migración a cuentas
    corporativas (falta Turnstile y el perímetro); **H-0020 cerrado** (bloquean
    producción 2: H-0019 y H-0008). **Sin valores, costos ni decisiones
    empresarias** (SDN, 2026-11-13): sin precios de IA ni de Render, sin la sección
    de oportunidad de mercado y sin las capturas que muestran precios. **Diagramas
    con norma propia** (`docs/integrador/DIAGRAMAS.md`, diagrama de referencia
    `partes/_referencia_diagrama.svg`): zonas grises, cajas blancas, un solo acento
    miel, flechas ortogonales rotuladas; `node docs/integrador/revisar_diagramas.js
    <parte>` verifica textos fuera de caja o encimados y colores fuera de paleta, y
    debe dar 0 problemas. Plataforma 0.68.04, ~113 páginas. **Tercera vuelta
    (2026-11-13, Plataforma 0.69.01)**: sin la Fiesta SUPARA; sin decir dónde va el
    logo de Colm3na (se va a mover al pie, más chico; las capturas quedan como
    están); sello «Uso interno · Reservado» como marca de agua en cada pantalla y
    cada hoja impresa; las pautas de diseño (XSD + patrones validados con la
    metodología de Emil Kowalski) en 5.14; y **acceso por link directo con PIN
    propio** (`/documento-integrador`, variable `INTEGRADOR_PIN`).

50. **Mesa de implementación** (2026-11-14, Plataforma 0.70.01,
    `PLAN_IMPLEMENTACION.md` I1–I14; pedido de SDN: una herramienta de guía y
    registro de la implementación que no haya que explicar). Pestaña
    **Implementación** en `/entornos` (proyectos, usuarios del sindicato,
    plan general, herramientas) y la **Mesa** en `/implementacion`, donde el
    sindicato entra con usuarios propios: tarjetas grandes por color (Pedido,
    Consulta, Entrega de archivo, Aprobación, Error, Aviso), un solo flujo
    que dice siempre quién tiene que responder, notas «solo equipo»,
    archivos con marca de datos personales y descargas registradas, carpetas
    Entrada / Salida, registro de aprobaciones, plan operativo de seis fases
    con hitos, códigos para nombrar todo (PE0001, AR000123, HI0001,
    PE0004-3) con relaciones y «Responder con…», avisos por mail y
    exportación en ZIP. El **Plan general de implementación**
    (`recursos/colm3na-plan-general-implementacion.html`, 12 páginas)
    reemplaza al Plan Maestro y al plan de septiembre. Hecho por agentes
    (4 de desarrollo, 2 de QA independiente: 18 defectos de servidor y 9 de
    pantalla corregidos antes del merge). **Vive en Pruebas con datos reales**
    (I3): las tablas `impl*` quedan fuera de todo clonado y recarga. **Queda
    de SDN**: nada; los hitos de La Bancaria los revisó SDN el mismo día
    (45, en `data/implementacion/hitos_bancaria.json`). Lo
    interno se numera aparte (I15) y la Entrega la cierra quien la recibe
    (I16).
    Ver "Herramientas" y HISTORIAL.md, «Mesa de implementación».

51. **Convenio y escalas** (2026-11-16, Plataforma 0.71.01,
    `PLAN_CONVENIO_ESCALAS.md` D1–D25; pedido de SDN): Herramienta de
    `/entornos` con la escala vigente del CCT 18/75 (rama, antigüedad o cargo,
    título y caja; cada valor con su etiqueta Publicado o Referencia), el
    convenio en fichas con buscador y la actualización automática de la grilla
    (buscar en labancaria.org, leer el PDF dos veces con IA, seis controles,
    publicar o retener). Las grillas pasaron de archivos a la base. Hecho por
    agentes Sonnet coordinados por Code, con desarrollo y QA independiente por
    bloque. El QA encontró una carrera al publicar, el inventario de CUIL sin
    la tabla nueva, entradas hostiles que daban 500, resúmenes y mapeos del
    convenio dudosos, una conectividad nueva que ningún control miraba, un C4
    flojo, y gasto de IA sin registrar cuando la respuesta venía mal formada:
    todo corregido. Ver «Herramientas → Convenio y escalas» y HISTORIAL.md.
    **Bloque 6 HECHO, la prueba real** (mismo día, Plataforma 0.71.04, corrida
    como Job de Render en Pruebas): **agosto**, la lectura automática coincide
    con la transcripta a mano en las 622 celdas, en las dos lecturas;
    **septiembre** la publicó el propio proceso con los seis controles en verde
    (193 importes con un único factor 1,01896125, desvío máximo un centavo), y
    es la vigente en Pruebas; **octubre** (el sindicato la publicó ese día)
    entró sola y quedó **retenida** por C1: una firma tapa una celda del PDF
    (Maestranza · Capataz Gral. · básico) y la IA devolvió vacío en vez de
    adivinar. La prueba destapó dos límites de la API que la IA simulada no
    mostraba (Sonnet 5.5 no admite la herramienta forzada; un esquema estricto
    admite hasta 16 campos anulables) y calibró dos reglas con SDN: **D26**
    (los topes de tramo del ROE aceptan 1 peso) y **D27** (un trimestre de
    conectividad vencido puede faltar y se conserva). Costo: unos US$ 0,50 por
    grilla (8 llamadas). **Mismo día, Plataforma 0.72.01 y 0.73.01**: D28
    (una celda tapada se completa por cálculo) y D29 (los comentarios de la IA
    no retienen), con lo que **octubre se publicó sola y es la vigente**; D30
    (tolerancias a $ 10); la vista de estado rediseñada en claro; y el proceso
    diario **prendido** en Pruebas (`ESCALAS_AUTO=1`). **2026-11-17, Plataforma
    0.74.01**: la vista Convenio se rehízo (D31 a D37): consulta con IA
    restringida (Haiku) y 149 preguntas frecuentes con convenio y ley separados,
    para que las cure el sindicato; ver «Herramientas». **2026-11-18, Plataforma
    0.75.01**: quedan 119 preguntas con respuesta concreta (D38 a D40) y hay
    pantalla para curarlas, con las preguntas en la base (D41). **Queda**: (b) marcar los resúmenes como
    revisados desde la herramienta (D21): **todavía no está construido**, hoy
    la pantalla solo muestra «sin revisar»; (c) el pase a la app del afiliado
    (D12), la vista de estado en `/admin` (D23) y la conectividad de un
    trimestre nuevo (retiene siempre).

52. **Grilla salarial y convenio en la app del afiliado** (2026-11-19,
    Trabajador 0.63.01, Plataforma 0.76.01, `PLAN_CONVENIO_ESCALAS.md` D42 a
    D48; pedido de SDN mientras se curan las preguntas). Módulo opt-in
    `grilla_convenio`; plataforma lo prende y elige el convenio del sindicato
    en su ficha (`Sindicato.convenio_grilla`, migración `e3a5c7d9b1f2`; vacío
    = ninguno, nunca se deduce por el nombre). Con las dos cosas, `/app` suma
    la pestaña «Grilla salarial y convenio» (después de Mis Recibos; acceso en
    la portada, `/app?tab=grilla`) con dos sub-vistas: **Grilla salarial** (la
    consulta de la herramienta, sin selector de modelo, sin IA, sin frecuentes
    y sin alusiones internas; sigue siendo consulta y no control) y
    **Convenio** (solo los artículos en texto literal por sección, las
    transitorias y «Descargar el convenio (PDF)», copia propia en
    `data/convenios/cct-18-75.pdf`; sin resúmenes ni situaciones). API
    `/api/app/grilla/{opciones,consulta,convenio,convenio.pdf}`: sesión de
    trabajador, módulo (403) y convenio asignado (404); mismo motor que la
    herramienta. Pantalla en `static/grilla_app.js` + `grilla_app.css` + una
    hoja por modelo (`static/temas/<modelo>-grilla.css`). **La herramienta de
    `/entornos` queda entera, transitoriamente.** El curado de preguntas sumó
    **Eliminar** (D48: estado `eliminada`, no aparece en ningún listado ni
    llega al afiliado ni a la IA, la semilla no la revive, su clave no se
    reutiliza). Tests `test_grilla_app.py`, `_pantalla` y `_qa`. **Queda**:
    decidir qué preguntas curadas suben a la app, y la vista de estado de las
    grillas en `/admin` (D23).

53. **XSII, Implementación inteligente** (2026-11-26, `PLAN_XSII.md` X1–X20;
    pedido de SDN: reducir drásticamente la primera implementación de un
    sindicato con un asistente que conozca todas las tareas). Tercera pieza
    de la Suite XSanders. **Bloque 0 HECHO**: motor genérico y catálogo de
    Colm3na (34 tareas en siete grupos, con dependencias duras y blandas,
    insumos y un control calculado por tarea), informe por consola y QA
    independiente (9 defectos corregidos antes del merge). El estado se
    calcula mirando la base, nunca se tilda; lo que no se puede calcular se
    confirma con registro, y cualquier usuario de plataforma puede completar
    una tarea a mano con motivo (X15, X16). El plan lista
    diez diferencias entre los hitos de la Mesa y el sistema, confirmadas
    contra el código.
    **Bloque 1 HECHO** (2026-11-26, Plataforma 0.78.01, contrato
    `docs/xsii/API.md`): la pantalla del equipo en `/entornos/xsii/{pid}`
    (botón «Abrir XSII» por proyecto en la pestaña Implementación; puerta del
    equipo de la Mesa, 404 en demo), con **Guía** (Play con el paso
    recomendado y por qué, alternativas, panorama angosto), **Tablero**
    (grupos, filtros por estado y por marca) y **Mapa** (flechas en ángulo
    recto solo por pasillos; al tocar una tarea se ilumina su camino), y la
    ficha de cada tarea con su control, insumos, enlace a la pantalla y las
    acciones. Tablas `XsiiDecision`, `XsiiInsumo` y `XsiiMovimiento`
    (migración `a4c6e8b0d2f4`; datos reales de Pruebas: fuera del clonado y
    del borrado de un sindicato, `db.XSII_TABLAS`), API
    `/api/entornos/xsii/*`. Reglas vigentes: **una tarea admite varias marcas
    a la vez** (confirmada y pospuesta, por ejemplo; «no aplica» y
    «completada a mano» se excluyen); **confirmar exige que el control pase y
    que el insumo haya llegado**; completar a mano y «no aplica» piden motivo;
    deshacer no borra, deja quién y cuándo; decidir toma un candado por tarea
    y revalida adentro; **una tarea con datos ya cargados no «espera un dato»**
    aunque el insumo no esté registrado (la ficha lo avisa); un insumo es
    `pedido` o `recibido` y puede apuntar a una tarjeta de la Mesa del mismo
    proyecto; «demorado» es pedido hace 2 días o más. Las reglas de «se puede
    o no» viven en `xsii/proyectos/colm3na/vista.py` (`regla_de_decision`),
    que usan la pantalla (`acciones`) y el POST. «Preguntame» está dibujado y
    apagado. **Tutorial** (X20) en Recursos: `recursos/xsii-tutorial.html`,
    fuentes en `docs/xsii/tutorial/`; crece con cada bloque.
    **Bloque 2 HECHO** (2026-11-27, Plataforma 0.80.01; decisiones de SDN:
    Sonnet 5.5 por defecto y el bloque incluye reclamar): **«Preguntame»**
    prendido en el paso recomendado, la ficha y el Mapa (`POST
    /api/entornos/xsii/p/{pid}/preguntar`). No es un chat: una pregunta por
    vez sobre un punto, sin historial. `xsii/asistente.py` (genérico, no
    importa `db`) corre un bucle de herramientas de solo lectura sobre el
    tablero ya calculado (`xsii/proyectos/colm3na/herramientas.py`); la
    llamada al modelo va FUERA de la sesión de base. **Toda cifra de dos o
    más dígitos y todo código de tarea de la respuesta tienen que salir de lo
    que devolvieron las herramientas**; lo que no pasa `validar` (cifras,
    códigos, enlaces, formato, invisibles, largo) sale como texto fijo del
    servidor. Nada del padrón ni de recibos viaja al modelo. Sexto uso de IA
    `xsii` (`precios_ia.USOS`, `ConfiguracionPlataforma.modelo_xsii`,
    migración `c7e1a3b5d9f2`), en `UsoIA` como `herramienta`; tope
    `XSII_IA_TOPE` (40 por usuario y hora). Sin clave queda apagado y lo
    demás anda; con `MOCK_EXTRACTOR=1`, simulado y avisado. **Reclamar un
    dato** (`GET`/`POST …/insumo/{clave}/reclamo`): el asistente solo
    PROPONE título y texto, la persona edita y confirma; «Reclamar en la
    Mesa» hace lo mismo sin IA con un borrador del servidor. Crea un Pedido
    en la Mesa del proyecto (o responde en la tarjeta enlazada si sigue
    abierta), deja el insumo `pedido` y el movimiento `insumo_reclamado`,
    todo o nada. Las funciones `impl_*` que toman un correlativo con `FOR
    UPDATE` releen la fila (`populate_existing`): valen con cualquier sesión.
    Límites sabidos: una cifra en letras o de un solo dígito no se controla.
    **La guía más clara** (2026-11-27, Plataforma 0.81.01, pedido de SDN):
    cada tarea del catálogo lleva `para_que` (una oración) y `pasos` (2 a 5
    instrucciones, verificadas contra las pantallas; un test controla largos y
    que no nombren rutas) y cada insumo `tipo` (`archivo` / `dato`) y
    `formato`. La pantalla los muestra como «Qué tenés que hacer» (numerado)
    y la banda ámbar «Se espera del sindicato»; «Preguntame» va en amarillo
    (`--miel`) y arriba; el Play tiene Atrás y Adelante a los costados
    (recorrido = orden del catálogo, `S.paso`), también en la ficha; control,
    dependencias, decisiones e historial quedan plegados. Una tarea nueva del
    catálogo tiene que traer sus `pasos`.
    **Bloque 3 HECHO** (2026-11-27, Plataforma 0.82.01): la primera **tarea
    asistida**, Seccionales y Sede Central desde planilla (EST-01), y el
    **protocolo de los cuatro momentos**: qué voy a hacer → ensayo (no guarda
    nada) → carga → control. Una asistida es un módulo de
    `xsii/proyectos/colm3na/asistidas/` registrado en `ASISTIDAS`
    (`describir`, `leer` pura, `ensayar`, `cargar`); las rutas son genéricas
    (`GET …/tarea/{codigo}/asistida`, `…/modelo.csv`, `POST …/ensayo`,
    `POST …/carga`) y la pantalla no tiene textos de una tarea puntual: la
    próxima asistida suma un módulo, no rutas ni pantalla. Reglas: CSV por
    archivo o texto pegado (no Excel), hasta 500 filas y 1 MB; el ensayo y la
    carga usan el MISMO parseo y la carga exige la `huella` del ensayo (409
    si el archivo cambió); la carga va en una transacción con candado por
    tarea **y por sindicato** (dos proyectos pueden apuntar al mismo), deja
    el movimiento `asistida_carga`, el insumo `recibido` y corre el control;
    **no confirma la tarea** (X15). De Seccionales: **una fila sin
    coordenadas entra «sin ubicar»** y EST-02 queda pendiente (X21, SDN);
    una que ya existe (mismo nombre sin mirar mayúsculas, acentos ni
    espacios) no se toca salvo «Actualizar las que ya existen», lo vacío no
    pisa lo cargado, `ve_todas` nunca baja y nada se borra (X22); las
    coordenadas de la planilla quedan `manual` (X23); no se geocodifica (ningún
    servicio externo). SDN confirmó X22 y X24 el 2026-11-27; X23 se revisó
    (abajo).
    **Bloque 4a HECHO** (2026-11-27, Plataforma 0.83.01, Admin 0.81.01,
    Trabajador 0.64.01): **Padrón desde planilla** (PAD-02), segunda
    asistida. **Las reglas por fila del alta masiva viven en
    `padron_carga.py`** (`procesar`): la usan `POST /admin/trabajador/masivo`
    (adaptador) y la asistida, así no pueden diferir; la carga toma un candado
    global `padron-carga` (dos cargas con un CUIL en común chocaban al
    guardar). **Reconocimiento de columnas** (genérico, en
    `asistidas/base.py`; también en Seccionales): la cabecera se detecta por
    sinónimos, el ensayo devuelve `mapeo` (columnas, `sin_usar`, `faltan`) y
    la persona lo corrige con `opciones.mapeo`; el mapeo entra en la huella.
    Un DNI no vale como identificación. Opciones con número (`total_declarado`
    → comparación declarado / en el sistema / diferencia), resultados grandes
    (`motivos`, `filas` solo las no válidas hasta 300). Hasta 20.000 filas y
    5 MB por carga (X27; 14 s medidos). Una seccional escrita que no existe:
    la persona entra sin seccional y queda dudosa, o afuera con la opción
    (X26). Quien ya está en el padrón solo recibe mail y fecha de afiliación.
    Nada de la planilla va a movimientos ni a «Preguntame». **Seccionales**:
    la columna `precision_geo` se respeta (`aproximada` entra dudosa; sin
    columna, `manual`: X23 revisada) y hay campo nuevo
    **`Seccional.responsable`** (migración `d3f5a7b9c1e4`; alta y edición del
    panel, ficha, app del afiliado y planilla). **Todo dato de una seccional
    que se dibuja en el panel o en la app pasa por escape** (`esc` / `escS`):
    antes nombre, dirección, horario, teléfono y mail iban crudos. X25 a X27
    las definió Code: a confirmar por SDN.
    **Bloque 4b HECHO** (2026-11-28, Plataforma 0.84.01, Admin 0.81.02):
    **Conceptos desde los recibos de muestra** (REC-04), tercera asistida y
    la primera con `entrada: "recibos"` (las otras son `"planilla"`).
    **X28 (SDN): la IA propone y la persona revisa; recién ahí se cargan, ya
    revisados.** Las reglas de Aprendizaje viven en `conceptos_carga.py`
    (`proponer`, `aplicar`): las usan `/admin/aprender*` (adaptadores, misma
    respuesta que antes) y la asistida. El ensayo lee UN recibo por pedido
    (la pantalla manda de a dos y junta las propuestas por código +
    empleador), con la IA fuera de la sesión de base, sin guardar nada y sin
    devolver identidad ni importes; tope `XSII_RECIBOS_TOPE` (120 por usuario
    y hora, por proceso). La carga es JSON, validada todo o nada, con el
    candado por tarea y por sindicato (que también toma
    `/admin/aprender/aplicar`: `Concepto` no tiene índice único). Lo que
    devuelve la IA se acota antes de usarse (`conceptos._recibo_acotado`: 400
    líneas, 300 caracteres). El recibo simulado (`MOCK_EXTRACTOR=1`) trae un
    CUIT de empleador válido. Límites sabidos: el nombre del archivo vuelve
    tal cual en la respuesta y una descripción leída con un nombre propio
    adentro viaja en la propuesta.
    **Bloque 5 HECHO** (2026-11-28, Plataforma 0.85.01): **la vuelta a la
    Mesa**. **X29 (SDN): cuando una tarea queda hecha XSII PROPONE marcar el
    hito de la Mesa y alguien del equipo lo acepta; nunca lo tilda solo.**
    Los hitos son texto libre, así que el vínculo se guarda aparte:
    `XsiiHito` (migración `e5a7c9b1d3f6`, en `db.XSII_TABLAS`), varios a
    varios, con sugerencias en `data/xsii/hitos_sugeridos.json` (10 de los
    45 hitos de La Bancaria; los demás son reuniones, acuerdos o el piloto y
    se marcan a mano). Un hito se propone si tiene tareas asociadas y todas
    están resueltas («no aplica» no cuenta; si todas lo son, no se propone);
    `POST …/hitos/{hid}/marcar` revalida adentro de la transacción (409 si
    dejó de estar propuesto) y tilda con `db.impl_tildar_hito` a nombre de la
    persona. Cuarta vista **Hitos**; en pantalla se dice **«asociar»**, no
    «enlazar». **Archivos de la Mesa**: `XsiiInsumo.archivo_id` se usa: la
    ficha lista los archivos de la tarjeta del pedido, avisa «Llegó un
    archivo en PE…» (`archivos_nuevos`, solo del lado sindicato y con el
    insumo `pedido`) y «Usar este archivo» lo fija y deja el insumo
    `recibido`; las asistidas de planilla aceptan `archivo_mesa` (tiene que
    ser el fijado a ESE insumo; cada uso registra la descarga en la Mesa,
    que el sindicato lee como «bajó X para cargarlo en el sistema»). Cambiar
    la tarjeta de un insumo suelta el archivo fijado. **Un archivo que no es
    CSV se rechaza por firma o extensión** (PDF, Excel, imágenes), subido o
    de la Mesa. «Preguntame» tiene `ver_hitos` (sin texto libre) y todo
    código de la Mesa de su respuesta tiene que figurar tal cual en lo que
    vio. Límite sabido: volver a reclamar un insumo reinicia la cuenta de
    «archivos nuevos».
    **Bloque 6 HECHO** (2026-11-28, sin cambios en la app): el **método**,
    `xsii/METODO.md`, genérico (no nombra al producto salvo en su última
    sección; `test_xsii_metodo.py` lo vigila, junto con que exista todo
    archivo que nombra): qué es y qué no, doce principios, las piezas, cómo
    aplicarlo a un producto nuevo, cómo se construye cada bloque, nueve
    lecciones del QA y qué falta para llevarlo a un repositorio propio (hoy
    están listos el motor y el asistente; el registro, las rutas, las reglas
    de decisión y la pantalla siguen mezclados con la app).
    **Textos claros** (2026-11-28, Plataforma 0.85.02, pedido de SDN al
    armar el tutorial de La Bancaria): la pantalla no dice «insumo» (es «el
    dato o archivo del sindicato»; lo vigila `test_xsii_textos_claros.py`),
    una tarea cuyo control pasa y espera confirmación muestra una sola chapa
    («Lista: falta que alguien la confirme»), cada cifra de un control tiene
    su frase en `vista.ETIQUETAS_CIFRA` (un control nuevo tiene que sumar las
    suyas), `tarea.aclaracion` avisa cuando una tarea hecha tiene una previa
    sin resolver, y confirmar una tarea con observaciones pide un segundo
    toque (la regla de confirmar no cambió).
    **Navegación y mini mapa** (2026-11-29, Plataforma 0.86.01, pedido de
    SDN al revisar el tutorial): toda pantalla y todo estado de XSII tiene al
    pie la misma barra, «Regresar», «Continuar» y «Salir» (ya no «Volver a
    Entornos»). **Continuar solo navega, nunca guarda**: donde el paso
    siguiente escribe (cargar) queda deshabilitado y dice qué falta («Para
    continuar: …»). Un estado nuevo de la pantalla tiene que resolver sus dos
    botones en `navEstado()` de `static/xsii/xsii.js`. Debajo de Panorama va
    un **mini mapa** de bolitas con el color de cada tarea y «Usted está
    aquí» (en Tablero e Hitos, una franja plegable con «Paso recomendado»);
    comparte `columnasMapa()` con la vista Mapa.
    **Detalle del control** (2026-11-29, Plataforma 0.87.01, pedido de SDN:
    «Preguntame» no sabía decir quiénes eran los administradores): un control
    puede devolver, además de cifras, `detalle` (grupos `{titulo, items,
    total}`, hasta 50 items de 120 caracteres, `grupo_detalle` en el motor):
    QUIÉNES o CUÁLES son lo contado. Se ve en la ficha, en «Lo que dice el
    control», y «Preguntame» lo usa para nombrarlos. **Solo estructura del
    sindicato** (administradores y usuarios del panel sin CUIL ni usuario de
    ingreso, seccionales, áreas, módulos, reglas, formularios, listas,
    empleadores por razón social, noticias, documentos, encuestas). **Del
    padrón de afiliados y de los recibos sigue sin viajar nada al modelo.**
    Qué tareas tienen detalle es una lista cerrada, `controles.CON_DETALLE`:
    un control nuevo con detalle se suma ahí a conciencia
    (`test_xsii_detalle.py` falla si no).
    **Una sola navegación y padrón flexible** (2026-11-29, Plataforma
    0.88.01, decisiones de SDN de a una): (1) **la barra del pie es la única
    navegación**: se sacaron «Volver a la guía», «Atrás / Adelante» de la
    ficha y de la Guía, y «Volver / Seguir / Cerrar / Listo» de las
    asistidas; el contador «Paso N de 34» queda como texto; una pantalla
    nueva no agrega botones de navegar propios. (2) «Para continuar: …» es
    una **banda ámbar** (`#x-nav-nota`, `role="status"`). (3) **X25
    revisada: XSII carga el padrón con solo CUIL válido y nombre**; sin
    provincia o localidad la persona entra SIN domicilio (bloque entero, no
    se guarda la calle suelta) marcada «Falta domicilio», y sin mail,
    «Falta mail». `padron_carga.procesar(..., domicilio_obligatorio=False)`
    solo desde la asistida: **«Alta masiva» del panel sigue exigiendo
    provincia y localidad**. El control de PAD-02 suma «Sin domicilio» y
    «Sin mail» y pasa con observaciones. **X26 y X27 confirmadas por SDN**
    como estaban. (4) El detalle de «Cuota sindical» (código y nombre del
    concepto) se queda.
    **Bloque 7 HECHO, plan COMPLETO** (2026-11-29, Plataforma 0.88.03): el
    tutorial interno (`recursos/xsii-tutorial.html`, fuentes en
    `docs/xsii/tutorial/`) quedó con el recorrido completo: 27 pasos y 68
    capturas rehechas contra la pantalla final (barra Regresar / Continuar /
    Salir, banda ámbar, mini mapa, detalle del control, padrón flexible), en
    tono neutral y sin referencias internas. Sus cifras dependen de la base
    de partida (`cargar_demo.py` + `cargar_lote_uom.py`). 
    **Marcar como pendiente y Reverificar** (2026-11-30, Plataforma 0.89.01,
    pedido de SDN: una tarea hecha por error no tenía vuelta atrás). Decisión
    nueva `reabierta`: solo sobre una tarea **hecha** (por control, confirmada
    o a mano), con motivo obligatorio; mientras está activa la tarea NUNCA
    resulta hecha (el motor la calcula como no resuelta y lo que depende de
    ella queda frenado) y, al registrarla, `confirmada` y `completada_a_mano`
    quedan inactivas en la misma transacción. Se sale confirmando o
    completando a mano de nuevo (quitan la marca) o con «Quitar la marca de
    pendiente»; no convive con «no aplica». Un hito ya tildado en la Mesa no
    se destilda. **Reverificar** (`POST …/tarea/{codigo}/reverificar`): corre
    el control en el momento, muestra el resultado con la hora y si el estado
    cambió, y deja el movimiento `control_reverificado` (como mucho uno por
    persona y minuto si nada cambió; con el candado por tarea); no cambia
    ninguna decisión. Tests `test_xsii_reabrir.py` y `_qa`. Las capturas de
    los dos tutoriales son anteriores a estos botones.
    **El tutorial de La Bancaria está en
    Recursos** desde el 2026-11-29 (Plataforma 0.88.02,
    `recursos/xsii-tutorial-bancaria.html`, 15 páginas y 28 capturas en un
    solo archivo sin script; fuentes en `docs/xsii/tutorial-bancaria/`): se
    rehace con `capturar.js` y `armar.py --recursos` cuando cambia la
    pantalla; `armar.py <carpeta>` arma la versión con cajas de opinión del
    artefacto (ver `docs/INDICE.md`). Queda reclamar
    desde un proyecto sin
    sindicato (el servidor lo admite, la pantalla no lo ofrece) y la primera
    consulta con la API real, que hay que mirarla en Pruebas.

54. **Afiliación en línea, prueba** (2026-12-01, Plataforma 0.90.01; pedido de
    SDN: simular el procedimiento de afiliación que haría un delegado, sin
    registrar nada). Herramienta de `/entornos` (404 en demo,
    `/entornos/herramientas/afiliacion-prueba`) con la marca de La Bancaria
    (el sindicato que se llame «Bancaria»; sin él, nombre y colores neutros) y
    un menú de delegado simulado. Recorrido: CUIL válido (módulo 11) y datos →
    DNI frente y dorso → selfie → recibo de sueldo de **hasta 3 años** (tope de prueba; la regla pensada es 6 meses, `afiliacion.MESES_MAX_RECIBO`) (foto
    o PDF) → verificación → **firma con el dedo** en un recuadro → cartel
    «Bienvenido/a X al sindicato Y». La verificación corre barato→caro y corta
    apenas algo se rechaza: datos locales → lectura del recibo con el mismo
    extractor y enmascarado de `/api/leer` (CUIL del recibo = el declarado,
    nombre, antigüedad dentro del tope, lectura incierta o adulteración → revisión)
    → los cuatro pasos de `identidad.py` (Didit). Rechazado no deja firmar;
    «para revisar» deja firmar y avisa que queda para una persona del
    sindicato. **No se guarda nada**: ni imágenes, ni firma, ni resultado
    (no usa `CasoHerramienta`); la respuesta no lleva CUIL, nombre ni DNI. La
    firma llega como PNG del lienzo y el servidor exige trazo y ancho mínimos
    (`afiliacion.firma_valida`). Comparte la clave `DIDIT_API_KEY` y el tope de
    intentos por CUIL y hora de la verificación de identidad. Reglas puras en
    `afiliacion.py`; rutas `/api/entornos/herramientas/afiliacion/*`
    (`estado`, `verificar`, `firmar`); pantalla `templates/afiliacion.html`
    (reusa el capturador de cámara de `identidad.html`). Tests
    `test_afiliacion.py` y `test_afiliacion_rutas.py`. Pendiente: probar con
    cámara y recibo reales, y decidir si la afiliación real pasa por la mesa
    del sindicato.

55. **Afiliación en línea por delegado** (2026-12-03, Trabajador 0.65.01,
    Admin 0.82.01, Plataforma 0.93.01; `PLAN_AFILIACION_ONLINE.md` A1–A22,
    contrato `docs/afiliacion/API.md`; pedido de SDN). Módulo opt-in
    `afiliacion_online`, apagado por defecto y presente en todos los
    entornos. El sindicato marca delegados en Trabajadores
    (`Trabajador.es_delegado`, menú «Más»; el Admin de Seccional, solo en la
    suya). **La marca de delegado se ofrece y se ve siempre, con el módulo
    prendido o apagado** (SDN, 2026-12-03, Admin 0.82.03): es un dato de la
    persona en el gremio; el módulo solo decide si tiene la pestaña «Afiliar».
    El delegado ve en `/app` la pestaña **«Afiliar»** (y su acceso en
    la portada) con un **QR que vence a los 10 minutos**
    (`qr.codigo_efimero` sobre `"afiliar:" + token`: el de la credencial no
    sirve para afiliar ni al revés), su tope diario y la lista de lo que
    inició (primer nombre e inicial, sin CUIL). Quien lo escanea entra a
    `/afiliarme` con un pase firmado de 60 minutos (el enlace del QR no queda
    en la barra) y hace todo ahí: datos, mail (código de 6 dígitos si hay
    canal), DNI frente y dorso, selfie, recibo, verificación de lo barato a
    lo caro (datos → recibo con el extractor y el enmascarado de `/api/leer`
    → los cuatro pasos de `identidad.py`; corta apenas algo rechaza), el
    texto de aceptación con la cuota del sindicato y la firma con el dedo.
    **Acepta el sindicato**: la solicitud llega a la pestaña
    **«Afiliaciones»** del panel (sección `afiliaciones`, alcance por
    seccional en la consulta, id ajeno = 404) con los datos, lo verificado y
    las fotos (cada apertura queda registrada); se acepta o se rechaza con
    motivo interno. Aceptar empadrona, crea la cuenta y manda el mail con el
    enlace para elegir la clave (`/afiliarme/clave`, 7 días, reenviable); la
    cuenta nace **nivel 4**, origen `afiliacion_online`. Reglas que quedan:
    **las fotos viven solo hasta resolver, o 30 días**; de un rechazo
    automático no se guarda nada de la persona, solo el intento
    (`AfiliacionIntento`, que es además el contador del tope diario); **sin
    cuota cargada no hay QR ni firma**, y en la solicitud queda el texto
    exacto que la persona aceptó; el delegado tiene que estar activo y tener
    cuenta con clave; quien ya tiene cuenta con clave por otro sindicato
    conserva sus datos y su clave; los topes (por delegado y día, por CUIL y
    hora, por IP) se anotan antes de gastar; todo archivo se reconoce por su
    contenido antes de cualquier verificación. Los datos del primer paso se
    validan antes de sacar las fotos (`POST /api/afiliarme/datos`, la misma
    función que la verificación, sin gastar ni guardar); **edad mínima 16
    años** (`afiliacion.EDAD_MINIMA`); **un texto de aceptación propio tiene
    que decir la cuota**: con el marcador `{porcentaje}` o escribiendo el mismo
    porcentaje que se guarda en ese pedido («2 %»), nunca otro
    (`afiliacion.dice_la_cuota`; Admin 0.82.03); y aceptar pide una
    confirmación dentro del modal. Sin `DIDIT_API_KEY` no se
    genera el QR. **El texto de aceptación es de muestra: lo tiene que
    revisar Legales.** La herramienta de prueba de `/entornos` (punto 54)
    queda como está. Tablas `SolicitudAfiliacion` y `AfiliacionIntento`
    (migración `c1d3e5f7a9b2`). Hecho por agentes, con QA independiente de
    servidor y de pantallas. Tests `test_afiliacion_online*.py`. **Queda**:
    probar con la clave real de Didit y la cámara de un teléfono, el texto de
    Legales (que además confirme la edad mínima) y decidir quién paga las
    verificaciones.

56. **Módulo Eventos** (2026-12-03, mismas versiones; `PLAN_EVENTOS.md`
    E1–E22, contrato `docs/eventos/API.md`; pedido de SDN: llevar a la app
    del sindicato lo hecho para SUPARA, con lo propio de SUPARA
    configurable). Módulo opt-in `eventos`, apagado por defecto y presente en
    todos los entornos. **Se generalizó lo que había, no se duplicó**: mismas
    tablas `Fiesta*` (con `sindicato_id`; NULL = el evento de la
    herramienta), mismo motor `fiesta.py` y mismo `mercadopago.py`. Pestaña
    **«Eventos»** del panel (lista y alta; cada evento se administra en
    `/admin/eventos/{id}`, con el aspecto «de gala» de la herramienta):
    varios eventos por sindicato en `borrador` / `publicado` / `finalizado`,
    de todo el sindicato o de una seccional, con reservas, cortesías, padrón
    propio por CSV, configuración, operadores y Puerta. **Quién saca entradas
    se elige por evento**: afiliados por la app (pestaña «Eventos» de `/app`
    y acceso en la portada, en los dos modelos; la identidad es el CUIL de la
    sesión y solo reserva un afiliado activo) o padrón propio del evento
    (página pública `/eventos/{id}`, legajo + DNI). **La puerta** la operan
    usuarios del panel con la sección `eventos_puerta` y operadores
    temporales del evento (`/eventos/{id}/puerta`, solo escanean). Dos
    secciones de permiso: `eventos` y `eventos_puerta`. **MercadoPago es por
    sindicato y lo carga solo plataforma** (usuario nominal, ficha del
    sindicato): credenciales cifradas, que nunca se devuelven; cada cambio
    queda en `LogPlataforma` sin el valor; el webhook es
    `/api/eventos/mp/webhook/{sindicato_id}`; quitarlas con reservas
    pendientes de pago pide una segunda confirmación. **Precio $ 0 = evento
    gratuito** (la reserva queda confirmada sin pago); un sindicato sin
    credenciales solo puede publicar gratuitos. **El ticket se elige entre 14
    modelos** (`ticket_modelos.py`: Gala más trece estilos del catálogo XSD,
    con o sin la foto del evento; una hoja por modelo en
    `static/fiesta/tickets/`, tipografías vendoreadas con su licencia, el QR
    siempre oscuro sobre blanco): el modelo viste la página entera de la
    entrada y el selector lo muestra en miniatura con los datos del evento.
    Reglas que quedan: las rutas `/fiesta*` de la herramienta solo ven
    eventos sin sindicato; `precio × tope por afiliado` tiene que entrar en
    un entero; borrar una seccional deja sus eventos para todo el sindicato;
    un id que no cabe en un entero es 404 en toda la app
    (`numero_fuera_de_rango`). **El logo de SUPARA queda solo en la
    herramienta**: un sindicato sin logo muestra su nombre en el ticket. Un
    evento con la fecha pasada no se publica y, pasado su día, no admite
    reservas ni cortesías; uno finalizado se sigue viendo con las entradas de
    la persona. Las fechas del módulo llevan el año. Migración `d2e4f6a8b0c3`. Tests
    `test_eventos*.py`, `test_secretos.py`, `test_ticket_modelos.py`. **Queda
    de SDN**: generar `SECRETOS_CLAVE` y cargarla en cada entorno, crear la
    aplicación de MercadoPago del primer sindicato y probar la cámara de la
    puerta en un teléfono. Llevar las pantallas de gestión a Laguna y
    Noticiero queda para una segunda vuelta (E10).

**Qué queda pendiente** — ver "Pendientes (features)" más abajo para el
detalle; resumen: (a) capacitación por-sindicato (además de la fija de
plataforma), (b) sacar "Cambiar clave" transitorio de plataforma antes de
producción real, (c) verificar los topes SS previos a 2025, (d) evaluar si
el editor de lienzo libre de Trámites llega a justificarse, (e) las etapas
2 a 4 de PLAN_ENTORNOS.md (organización de GitHub + CI, runbook y accesos,
traspaso), que reemplazan al viejo pendiente de "staging en Render".

**Próximo paso**: mergear `areas-permisos-v2` y desplegarla a pruebas
(punto 21). Después, la Etapa 2 de `PLAN_ENTORNOS.md` (repo en una
organización de GitHub, reglas de rama, CI que corra cada `test_*.py` por
separado, devcontainer). En paralelo sigue vivo lo de
[`BACKLOG.md`](BACKLOG.md): fases 2–4 de validaciones
(sistema/lista/externa). El merge de `areas-permisos` y el sprint "Admin de
Seccional" que figuraban acá los absorbió el punto 21: la rama vieja quedó
126 commits atrás y se portó sobre `main` en vez de mergearse.

## Pendientes (features)
1. Capacitación por-sindicato: hoy solo hay contenido FIJO de plataforma
   ("Entendé tu nuevo recibo de sueldo", vale para todos por igual porque
   es ley nacional). Falta diseñar cómo cada sindicato podría sumar SU
   PROPIO contenido además de eso.
2. Quitar la pestaña transitoria "Cambiar clave" del panel de plataforma antes de
   producción (permite cambiar la clave de cualquier usuario; está marcada con una
   advertencia visible). Es un riesgo de seguridad, sacar antes de usuarios reales.
   Se deja a propósito mientras dure la etapa de demos y pruebas.
3. Los topes de base imponible previos a 2025 siguen marcados
   `por_verificar` (menor urgencia) — ver "Topes de base imponible" en
   HISTORIAL.md. El primero ya no: la semilla arrancaba en un "2015-01" de
   $37.191,95 que no existe, y un recibo real de feb-2015 mostró el valor
   correcto, $36.531,48 desde 2014-09 (Res. ANSES 449/2014, migración
   `e28e33b0aec5`). Los siguientes pueden tener errores parecidos.
4. **Editor visual de formularios de Trámites con lienzo libre (drag X/Y)**,
   evaluado y pospuesto: se implementó en su lugar un camino más liviano
   (ancho por campo + reordenar arrastrando en lista + vista previa en
   vivo) que cubre el mismo problema real a menor costo — ver "Constructor
   visual de Trámites" en HISTORIAL.md. Revisar si en algún momento el
   lienzo libre se justifica.
5. Entornos separados (Pruebas / Demo / Desarrollo en la nube / Prod):
   plan por etapas en [`PLAN_ENTORNOS.md`](PLAN_ENTORNOS.md). **Etapas 0
   (repo) y 1 (Render) HECHAS** el 2026-09-03 (ver punto 19 de "Estado
   actual"). Quedan las etapas 2 a 4: organización de GitHub + CI, runbook
   y accesos, traspaso de la operación diaria a dos devs.
6. **Asistente del Panel Sindical** (construido 2026-09-05, 7 bloques,
   mergeado a `main` el mismo día como Admin 0.29.01):
   chat en lenguaje natural que traduce la pregunta del admin a los filtros
   que el panel ya tiene, los aplica y resume con los números reales, más
   el filtro por afiliado del panel y el dictado por voz. NO es RAG ni el
   bot del convenio. Ficha rectora con contrato, decisiones, privacidad y
   medición: [`docs/ASISTENTE_PANEL.md`](docs/ASISTENTE_PANEL.md). Lo que
   sigue pendiente es la medición periódica del prompt (`probar_asistente.py`).
7. **Módulo Encuestas** (anónimas y nominales al padrón): plan acordado
   decisión por decisión el 2026-09-11, **antes de tocar código**, en
   [`SPRINT_ENCUESTAS.md`](SPRINT_ENCUESTAS.md) — 24 decisiones, modelo de
   datos, seis fases y los cuatro tests de privacidad. **Fases 0 y 1
   HECHAS**: el modelo (padrón y urna separados), el módulo `encuestas`
   opt-in con sus dos secciones de permiso, y el **constructor** en la
   pestaña Encuestas de `/admin` — diez tipos de pregunta (los de
   CampoTramite más escala y ranking; archivo solo en las nominales),
   reordenar arrastrando, vista previa del lado del afiliado y congelado
   con corrección de erratas. **El disclaimer lo arma el servidor**
   (`GET /admin/encuesta/disclaimer`), no el JS: es una promesa sobre qué se
   guarda y no puede haber dos versiones. **Fase 2 HECHA**: publicar (fija
   el padrón, una fila por destinatario, y congela el umbral), cerrar
   anticipado, y la pestaña Encuestas del trabajador — responder con
   revisión previa y una sola vez por persona. En una NOMINAL el vínculo
   respuesta→persona vive en `RespuestaNominal`, tabla aparte y con la
   flecha apuntando a la urna: así `RespuestaEncuesta` sigue sin ninguna
   columna que lleve a alguien y el anonimato de las anónimas no depende de
   acordarse de dejar un campo en NULL. **Fase 3 HECHA**: publicar deja al
   admin en el paso de **avisar** (publicar una encuesta y que nadie se
   entere de que existe es la falla más cara), con la notificación al
   **padrón fijado** —nunca a un criterio elegido aparte, si no "leídas /
   no leídas" se mediría contra otro universo que "respondieron"—, la
   noticia pública con la misma vigencia que la encuesta, y el
   recordatorio, que va **solo a los que faltan** (se sabe del padrón, sin
   mirar la urna: funciona igual en las anónimas) y **uno por día**: cuatro
   recordatorios y el afiliado apaga las notificaciones de la app, y ahí se
   pierde el canal para todo. Los borradores de esos textos los arma el
   servidor (`encuestas.texto_aviso` / `texto_noticia`, vía
   `GET /admin/encuesta/avisos`) por lo mismo que el disclaimer: el
   lanzamiento y el recordatorio tienen que decir lo mismo sobre el
   anonimato. El aviso lleva al afiliado a responder **solo mientras la
   encuesta siga abierta**. **Fase 4 HECHA**: el dashboard de cada encuesta
   (`/admin/encuesta/<id>/resultados`, sección `encuestas_resultados`, con
   los agregados en `resultados_encuesta.py` — es a Encuestas lo que
   `dashboard.py` al Panel Sindical). Abre con los cuatro indicadores
   (participación, avisos leídos, ritmo y estado) y debajo un gráfico por
   pregunta, con filtros por los cortes que ESA encuesta guardó. Tres cosas
   que no son de la pantalla sino del servidor: **el umbral se aplica en el
   SQL** —un grupo anónimo por debajo del mínimo no se calcula ni viaja, y
   solo rige en las anónimas, porque en una nominal el admin ve respuesta
   por respuesta con nombre y apellido (es lo que el CSV nominal entrega)—,
   **el recorte por seccional (N18)** —la seccional ahora VE la encuesta
   central, con el filtro de su seccional impuesto desde la sesión, y
   `_exigir_alcance_encuesta` le frena editarla, publicarla, cerrarla,
   borrarla o duplicarla aunque arme el POST a mano— y **lo que ve el
   afiliado al cerrarse** (N12): totales generales, sin cortes y sin los
   textos libres, que se sacan en el servidor. La curva de ritmo se cuenta
   sobre una PREGUNTA TESTIGO (una obligatoria de las que dejan una sola
   fila por persona): contar filas de la urna contaría opciones, no gente.
   **Fase 5 HECHA**: exportar y evolución. El CSV sale del MODO de la
   encuesta y no de un parámetro (N20): en una **nominal**, una fila por
   persona con nombre, CUIL y respuestas —todo el padrón, con columna
   "Respondió", porque la lista de los que faltan es media razón para
   bajarlo—; en una **anónima**, solo conteos y porcentajes con el umbral
   ya aplicado, nunca fila por respuesta: si saliera crudo, cualquiera
   filtra "Rosario + Empresa X" en la planilla y se queda con dos filas que
   identifican a dos personas. El archivo baja el grupo que se está viendo
   (los filtros lo acompañan) y **cada descarga queda en el historial**
   (quién, cuándo, qué y cuántas filas): si algún día se filtra una
   planilla, es lo único que permite saber de dónde salió. La **evolución**
   (N23) compara las tomas sucesivas del mismo linaje —`duplicar_encuesta`
   aplana el `origen_id` a la raíz, así que la familia sale de una
   consulta—, emparejando preguntas por orden y tipo, con el umbral de cada
   toma: una toma chica no aporta punto en vez de aportar uno que
   identifique gente. La **tarjeta del afiliado** contesta antes de entrar
   las tres preguntas que hacen que una encuesta se postergue —y postergada
   es no respondida—: si es anónima, cuántas preguntas tiene y cuántos
   minutos lleva (`encuestas.minutos_estimados`, redondeando para arriba:
   prometer de menos es peor), más la barra de avance del PERÍODO con los
   días que faltan, contados en el servidor y no con el reloj del teléfono.
   La única tarjeta a todo color es la abierta y sin responder: si todas lo
   fueran, ninguna resaltaría. Y el panel de Encuestas se abre en **dos
   pastillas** (ver/editar y crear, namespace `.enc-subtab` propio como el
   resto de las sub-pestañas): el constructor es largo y dejaba la lista tan
   abajo que parecía otra sección. Arranca en la lista salvo que no haya
   ninguna encuesta todavía. **Fase 6 HECHA, sprint cerrado**:
   `demo_encuestas.py` siembra 96 afiliados sintéticos y **tres tomas de la
   misma encuesta** en el tiempo, con una historia que se puede contar en
   voz alta mirando la pantalla (el clima mejora, la preocupación se corre
   del sueldo a la seguridad, y Córdoba mejora menos que Rosario para que
   el filtro por seccional muestre algo), más una nominal abierta. El
   módulo no se puede mostrar con tres afiliados: el umbral escondería todo
   y la evolución no existiría. En la demo, Prensa Central arma encuestas Y
   lee resultados y Prensa Córdoba SOLO lee, que es lo que muestra que las
   dos secciones de N17 no son la misma cosa.
   **Ampliación del dashboard (2026-09-12, pedido de Sd probando La
   Bancaria)**: los filtros pasaron de desplegables a **pastillas
   multi-selección** (un `<select>` esconde las opciones y no deja combinar)
   con la cantidad de GENTE al lado de cada una —contada sobre la pregunta
   testigo, porque contar filas de la urna decía 125 donde hay 15—, más un
   **calendario** de rango sobre el día que guarda la urna (recorta los
   gráficos y el ritmo, nunca el padrón, que no sabe cuándo respondió cada
   uno). Cada pregunta se puede ver en **barras, torta o tabla** —la tabla
   es la que da los números exactos— y la escala muestra mediana y extremos,
   no solo el promedio. Y lo central: **tocar una respuesta abre el cruce**
   (`/admin/encuesta/cruce`), que dice DÓNDE se concentra comparando contra
   el general ("Algo tenso: 44% en Sede central contra 29% general, +15").
   Contra los cortes siempre; **contra las otras preguntas solo en las
   nominales**, porque eso exige saber que dos respuestas son de la misma
   persona y en una anónima esa unión no existe — la pantalla lo explica en
   vez de disculparse. El umbral y el recorte por seccional (N18) rigen
   también ahí: si el cruce los ignorara, bastaría con tocar una barra para
   saltearlos.
   Y los filtros son **asociativos**: al elegir un empleador que deja 10
   casos, las pastillas de los demás cortes se recalculan contra ese recorte
   ("Córdoba 3 / 11") en vez de seguir mostrando el total, que es un número
   que miente justo cuando se lo está mirando. Cada corte se cuenta con los
   OTROS filtros y no con el suyo —si no, quedaría una sola pastilla y no
   habría con qué cambiar de opinión—, salvo la seccional IMPUESTA por N18,
   que sí se filtra a sí misma para no dejar leer de refilón cuánta gente
   respondió en las otras.
   **Mapa de participación por seccional (2026-09-13)**: las burbujas del
   Panel Sindical, aplicadas a otra pregunta. El tamaño es cuánta gente
   respondió y el color qué porcentaje de SU padrón es eso, con escala fija de
   0 a 100% —una participación del 70% tiene que verse igual de oscura con el
   filtro puesto que sin él—. Sale del **padrón** fijado al publicar y no de
   la urna, porque es el único que sabe a cuántos se les preguntó: sin
   denominador no hay porcentaje (y por eso puede diferir de la pastilla, que
   cuenta respuestas en la urna con la seccional congelada al responder; la
   pantalla lo dice). Tocar una burbuja llama al MISMO `alternar('seccional')`
   que la pastilla, así que no hay dos estados que se desincronicen. Como en
   el Panel, **ignora su propio filtro** (es el selector) pero **no el
   impuesto por N18**, y no existe si la encuesta no guarda el corte de
   seccional.
   **Detalle completo en HISTORIAL.md** ("Módulo Encuestas").
   Lo central: el anonimato se sostiene por la FORMA de las tablas (padrón
   y urna separados, sin vínculo posible), no por un cartel.
8. **Motor de recibos v2** — plan acordado el 2026-09-04, **sin empezar**:
   [`PLAN_MOTOR_V2.md`](PLAN_MOTOR_V2.md), ocho bloques en orden de
   dependencia. Lo central: **tres lecturas cortas en vez de una grande**,
   **la confianza pasa a ser de cada renglón y no del recibo entero**, y un
   **cierre aritmético como compuerta** entre leer y juzgar — si lo leído no
   cierra contra los totales impresos, el recibo no se valida y se dice
   "lectura incierta" en vez de inventar una diferencia. El bloque 0 (golden
   set de 60 recibos reales anotados a mano + línea de base del motor de
   hoy) **no toca el motor y es el que bloquea todo lo demás**: sin ese
   número no se puede saber si la v2 mejora. Convive con el motor actual
   detrás de la variable `MOTOR_V2`. El avance ítem por ítem se lleva en el
   tablero compartido "Motor v2 · Avance"; el informe en lenguaje llano para
   analistas está en la landing `/entornos` (recurso `motor-recibos`).
   **Antes va el paso cero: enmascarado** —plan acordado el 2026-09-24,
   **bloques 1 a 4 hechos** (medido con la IA real: tapar no cambia la lectura);
   **en Pruebas en modo activo** desde el 2026-09-24, con los registros en
   `/plataforma` → Uso de IA → Enmascarado. Diagnóstico TRANSITORIO (solo
   local/pruebas, `ENMASCARADO_GUARDAR_IMAGENES=1`): guarda la imagen original
   y la enviada a la IA por 7 días en `imagenenmascarado`; se saca al terminar
   la etapa de pruebas (`enmascarado.py`, puro: qué se tapa;
   `lectores.py`: PDF digital con pypdfium2 y fotos con Tesseract vía
   `tesserocr`, sin Docker; `preparacion.py`: el enganche en las rutas,
   con registro en `registroenmascarado`), [`PLAN_ENMASCARADO.md`](PLAN_ENMASCARADO.md)—: lo que
   identifica a la persona (CUIL, nombre, DNI, legajo, cuenta, CUIT y razón
   social) se tapa en el servidor antes de salir hacia la IA y la identidad se
   rearma del lado nuestro. Es MEJOR ESFUERZO (ver Decisiones tomadas).
   **Ficha rectora: [`docs/ENMASCARADO.md`](docs/ENMASCARADO.md)** (estrategia
   mixta en prueba, qué necesita la IA, cómo se mide, lo abierto),
   variable `ENMASCARADO` = `apagado`/`sombra`/`activo`. Absorbe el enganche
   D7 del motor v2. Sale de una arquitectura de Chat del 2026-08-28 que nunca
   se había bajado al repo (`docs/chat/2026-08-28-arquitectura-enmascarado-pii.md`).

9. **Cuelgue del panel (2026-09-18, Pruebas): corregido y en Pruebas desde el
   2026-09-19** (PR #6). Causa y correcciones C1–C8 en
   `docs/chat/2026-09-19-cuelgue-dashboard-conexiones.md` y en HISTORIAL.md
   ("El cuelgue del Panel Sindical en Pruebas"); `carga/k6/test3_panel.js`
   dio APROBADO contra Pruebas. **Cerrado el 2026-09-23**: con la versión nueva ya viva en la demo se
   cargó `/healthz` como Health Check Path en `mitrabajo-demo` (estaba
   vacío; ponerlo antes de promover habría hecho fallar sus deploys,
   porque esa ruta no existía en la versión anterior). Si una app no responde:
   `docs/OPERATIVA.md` §9.
10. **Registro confirmado por mail y niveles de fiabilidad** (H-0017, R2 y
    R3): plan en [`PLAN_REGISTRO.md`](PLAN_REGISTRO.md), **código HECHO**
    (ver "Estado actual" 32). **Dominio en Cloudflare y Resend configurados**
    (SDN, 2026-11-13; en migración a cuentas corporativas). Queda crear el sitio
    de Turnstile y cargar `TURNSTILE_SITE_KEY` y `TURNSTILE_SECRET` en Pruebas. Después: smoke test del
    widget en Pruebas y H-0017 → Solucionado. Pendientes menores anotados en
    BACKLOG.md (bitácora de acciones del panel, teléfono como segundo canal).
11. **Panel Sindical v2 con Preact** (2026-10-12; **D9 decidida el
    2026-10-25: la v2 REEMPLAZA a la v1**, sirve `/admin/dashboard` en todos
    los entornos, `/admin/dashboard-v2` redirige ahí con la misma query, y
    `templates/dashboard.html` + `static/dashboard.js` se borraron; con los
    dos modelos de diseño, hojas `static/temas/<modelo>-tablero.css`, y los
    gráficos toman sus colores de las variables `--graf-*` del modelo. Lo que
    sigue es la historia del piloto): [`PLAN_DASHBOARD_V2.md`](PLAN_DASHBOARD_V2.md). Primer piloto
    de una capa de componentes: Preact 10.29.8 + htm 3.1.1 vendoreados, sin
    build, en `/admin/dashboard-v2` (solo local y Pruebas) al lado de la v1,
    con los mismos endpoints y sin tocar el backend. Estética mejorada sobre
    un mockup previo, con animaciones en gráficos, KPIs y modales; mientras
    dure, la v1 recibe solo arreglos. **Bloque 0 HECHO** (2026-10-12): robot
    de paridad `e2e/test_paridad_dashboard.py` (7 combinaciones, mide la cola
    de 4 en el navegador, compara datos y pedidos). **Bloque 1 HECHO**
    (2026-10-12, Admin 0.50.01): `/admin/dashboard-v2` con las puertas de la
    v1 y 404 sin distintivo, `templates/dashboard_v2.html`, los módulos se
    importan POR NOMBRE y `main._importmap_panel_v2()` los traduce a su
    archivo con sello (recorre `static/panel_v2/`: un archivo nuevo entra
    solo), enlace entre versiones solo con distintivo, y
    `test_dashboard_v2.py` (puertas, todo import resuelve por el mapa, nada
    de `innerHTML`, SHA-256 de lo vendoreado). **Bloque 2 HECHO**
    (2026-10-12, Admin 0.50.02): `static/panel_v2/estado.js` (estado y
    reductor, puros) y `api.js` (pedidos con la cola de 4, reintento del 503,
    403 y 422), probados con Node en `test_dashboard_v2_nucleo.py` **contra
    la v1 misma**: se extraen sus funciones de `dashboard.js` y tienen que dar
    los mismos parámetros con miles de direcciones al azar. Una rareza de la
    v1 que salió de ahí (sin `sal_min` se pierde el `sal_max`) quedó copiada a
    propósito y anotada en BACKLOG.md, para arreglarla en las dos (D10).
    **Mockup de D5 hecho y elegida la dirección B, "Sala de mando"**
    (`disenos/panel-v2-propuestas.html`, fuera de git). **Bloque 3 HECHO**
    (2026-10-12, Admin 0.51.01): la barra de período y filtros puestos, el
    cajón con el resto (calendario, formato, seccionales, empresas, salario,
    afiliado) y los 10 indicadores sobre la tarjeta oscura, con el número que
    corre. El cajón va AFUERA de `<main>` (`panel/capa`): `.mesa-cont` arma su
    propia capa con z-index 1. El robot compara la v2 con la v1 en
    indicadores y filtros en las 7 combinaciones y manejando los controles, y
    exige que la v2 no pida nada que la v1 no pida. **Bloques 4 a 6 HECHOS**
    (Admin 0.52.01): gráficos con transición del valor viejo al nuevo,
    semáforo, mapa, explorador, modal "Ver" y el Asistente con voz
    (`panel/graficos`, `panel/explorador`, `panel/asistente`). **Bloque 7**:
    `test_paridad_v1_v2` en verde en las 7 combinaciones (mismos datos y
    mismos pedidos) y robots que manejan la v2 y comparan con la v1 paso a
    paso, el del Asistente con respuestas simuladas (alcanza una
    `ANTHROPIC_API_KEY` falsa). Medido en HTTP/2 como Render: mismo tiempo
    hasta los indicadores (1,73 s contra 1,74 s) pero **+22 KB de JS
    comprimido** (+15%), así que la cuarta condición de D9 no se cumple por
    peso. `<link rel="modulepreload">` por módulo, para que no bajen en
    cascada. **Falta: que SDN la use en Pruebas y decida (D9) reemplazar,
    seguir conviviendo o descartar.** El reemplazo NO se hace sin esa
    decisión. SDN la probó y pidió conservar las dos mientras mejora la v2.
    **Movimiento, caso cero** (2026-10-12, Admin 0.53.01): tokens de duración
    y curva en `panel_v2/panel.css` que también lee Chart.js
    (`panel/movimiento`); cada panel entra y se dibuja cuando se lo mira y no
    cuando llegan los datos (la causa de que "casi no se vieran"); modal que
    abre al clic con esqueleto; hover solo con mouse; presión en botones;
    marca de pestaña que se desliza; esqueletos con brillo; tooltips de la
    casa. Reglas en `diseno-mi-trabajo` → "Movimiento"; robot
    `test_la_v2_con_movimiento`, el único que corre sin reducir movimiento.
    **Segunda vuelta** (2026-10-13, Admin 0.53.02): SDN los seguía viendo
    rápidos y el modal brusco. Medido, el modal estaba al 95% a los 150 ms:
    duraciones de presentación (gráficos 1,4 s en cascada, modal 650 ms que
    llega desenfocado y se enfoca) y una curva `--ease-entrada` que reparte
    el recorrido. Con "reducir movimiento" ya no queda todo quieto: fundidos
    suaves y un aviso que dice cómo apagarlo. **Tercera vuelta** (Admin
    0.53.03): esperar ya no es una pantalla gris. El modal se arma con lo que
    la fila ya sabe y crece de a poco; los paneles trazan su grilla; al
    filtrar, una línea fina arriba en vez de ponerse translúcidos; y el
    explorador arma sus filas en cascada, marca la fila bajo el mouse y sus
    totales corren. **Llevado a todos los modales de la plataforma**
    (2026-10-13; Trabajador 0.45.02, Admin 0.53.04, Plataforma 0.43.05): ver
    "Los modales se mueven" en Decisiones. De paso se corrigió que en `/admin`
    cinco modales quedaban debajo de la barra de pestañas y, en un trámite
    largo, sin título ni X visibles. Y a las vistas de Trámites del afiliado
    y de la empresa, que no son modales (`data-mov-vista`, Trabajador 0.45.03),
    y a TODAS las pestañas y sub-pestañas de las cuatro apps (Trabajador
    0.45.04, Admin 0.53.05, Plataforma 0.43.06).
12. **Asistente de trámites e importación de formularios** (prototipo de Chat
    del 2026-10-16, **construido el mismo día como Herramienta de `/entornos`**,
    ver "Estado actual" 34 y "Herramientas"): el JSON `colm3na.tramite` v1
    sale con la forma exacta de `_campos_tramite_validos`. **El importador
    está HECHO desde 2026-10-28** (crea el tipo como borrador en el
    sindicato, ver "Herramientas"). **Lo que queda**: probarlo con un trámite
    acordado con La Bancaria, la entrada por foto o PDF del formulario
    actual, y el uso desde el panel del sindicato. Criterios: las correcciones van por el chat del
    trámite; los formularios encadenados son solo para datos nuevos después de
    la aprobación.
14. **El Admin de Seccional acotado en todo el panel**
    (`PLAN_ALCANCE_SECCIONAL.md`, 2026-10-17): **COMPLETO el mismo día**,
    los seis bloques. Ver "Estado actual" 37 y la auditoría de cierre en
    `docs/chat/2026-10-17-auditoria-alcance.md`. Queda, si un sindicato lo
    pide, Empleadores con seccional (opción b del plan).
13. **Listas del sindicato y validaciones por función en Trámites**
    (`PLAN_LISTAS_VALIDACIONES.md`, acordado el 2026-10-16, D1–D7; **bloque
    1 HECHO**, ver "Estado actual" 35): plantillas tipadas (grupo familiar,
    datos del afiliado, lista simple) sobre una tabla genérica que sube el
    admin desde una pestaña Listas propia; validación de fuente `funcion`
    (requisito para iniciar, validación de campo, campo calculado) con la
    sintaxis de las Reglas y nombres cerrados; dos fechas nuevas en el
    padrón. **Los cinco bloques HECHOS el 2026-10-16** (ver "Estado actual"
    35): cierra las fases 2 y 3 de validaciones del BACKLOG. Queda la segunda
    vuelta de empresa (D7) y la fuente `externa` (fase 4).

## Herramientas (solapa de `/entornos`)

Asistentes de la implementación: desarrollos chicos que ayudan a poner en
marcha un sindicato y **no van en las apps de sindicato ni de trabajador**.
Existen donde existe `/entornos` (local y Pruebas, 404 en Demo) y con su
misma puerta (`_exigir_herramientas`, `_exigir_pase`). Cada herramienta abre
su página (`/entornos/herramientas/<nombre>`) y la pestaña solo la presenta.

**Calculadora bancaria** (`templates/calculadora_bancaria.html`, rutas
`/api/entornos/herramientas/bancaria/*`):
- **El cálculo lo hace el servidor** (`grilla_bancaria.calcular_recibo`,
  puro); el navegador solo muestra. Al guardar un caso el esperado y las
  diferencias se RECALCULAN con la entrada: no se guarda lo que mande el
  navegador. Tolerancia de $ 1 al comparar. La diferencia se pinta en
  amarillo hasta el 1% de lo esperado y en rojo arriba de eso
  (`grilla_bancaria.gravedad`): es SOLO el color, no cambia qué coincide. Los
  totales van en celeste.
- **Una grilla por mes**, en `data/grillas_bancarias/AAAA-MM.json`. Una
  nueva es un archivo nuevo (procedimiento en `docs/cct-1875-bancarios.md`):
  la calculadora la ofrece sola y las constantes del lote pasan a ser las de
  la más nueva. `test_calculadora_bancaria.py` controla cada grilla (todo
  básico sobre el piso es coeficiente × la misma unidad: atrapa un dígito mal
  copiado).
- **El recibo real entra a mano o leído por la IA** (`POST .../bancaria/leer`,
  el mismo extractor y enmascarado que `/api/leer`, tipo `herramienta` en
  Uso de IA). `grilla_bancaria.mapear_recibo_leido` ubica cada línea por lo
  que dice, no por su código; lo que no reconoce y los reintegros van a
  "renglones que la calculadora no tiene", nunca a un renglón ajeno. Solo
  vuelven importes: ni el archivo ni el nombre o CUIL se guardan ni se
  devuelven. La lectura va en su propio recuadro, con la espera del afiliado
  (aro con reloj y fases).
- **Lo que dice el recibo se PROPONE, nunca se aplica solo** (SDN,
  2026-10-13): el básico del recibo real, leído o cargado a mano, sugiere la
  categoría con un botón "Ajustar al recibo"; un adicional que el recibo trae
  y la calculadora no tiene elegido sale como renglón con esperado $ 0, y si
  el recibo lo dice sin dudas (un importe de la grilla), con un botón que
  tilda o elige el control (`grilla_bancaria.ajuste_sugerido`; también el ROE,
  el título, la zona y la conectividad cuando difieren). En el recuadro de la
  IA, "Ajustar todo al recibo".
- **Lo que no es de convenio va a "Otros del recibo", a la par** (SDN,
  2026-10-13; `grilla_bancaria.otros_del_recibo`): los renglones que la
  calculadora no tiene se suman en su propia columna, en violeta y "sin
  chequear", sin tocar la de convenio. Un haber remunerativo arrastra sus
  aportes (mismo % y tope) y la cuota (supuesto), y cada diferencia es
  recibo − (convenio + otros): lo que no cierra es de convenio.
- **v2 en Preact, conviviendo con la v1** (2026-10-14, pedido de SDN,
  mismo criterio que la v2 del Panel): `/entornos/herramientas/calculadora-bancaria-v2`
  (`templates/calculadora_bancaria_v2.html` + `static/calc_v2/`, importmap
  `main._importmap_calculadora_v2`), con un botón de ida y vuelta. MISMAS
  rutas de la API: no hay cálculo nuevo. Lo nuevo es la interfaz: importes
  que corren de un valor a otro, el ✓ que se dibuja, filas que entran,
  veredicto con barra por valor y luz cuando todo coincide, lo que toca un
  "Ajustar" se ilumina, tarjetas con textura y luz que sigue al mouse. Solo
  con los tokens de `movimiento.css`. Tests: `test_calculadora_bancaria_v2.py`.
  **SDN eligió la v2 (2026-10-14)**: la pestaña Herramientas abre la v2; la
  v1 sigue a un botón de distancia y no recibe cambios.
- **Lo que se propone y espera una acción va en fucsia y titila**
  (`--propuesta`, clase `propuesta` + `data-propuesta`; SDN, 2026-10-14): la
  categoría y cada "Ajustar al recibo", nunca en el ámbar de los botones ni
  en el amarillo de las diferencias leves, que son permanentes. El veredicto
  dice cuántos ajustes hay pendientes y lleva al primero. Una propuesta
  aplicada se va sola (el servidor deja de proponerla).
- **Alcance dicho en pantalla**: solo el mes; no contempla retenciones ni
  reintegros de Ganancias ni conceptos de períodos anteriores.
- **Supuestos marcados en pantalla** (`supuesto: true` en el renglón): el
  nombre "Complemento salario conformado", y guardería y conectividad como no
  remunerativos. El Día del Bancario va no remunerativo por el acta de 2020.
  Ganancias no se calcula: se carga a mano.
- **Casos** (`CasoHerramienta`, genérica por `herramienta`): entrada,
  esperado, real, diferencias, banco opcional y nota; **sin nombre ni CUIL**.
  Estados nuevo / revisado / aplicado / descartado, con quién y cuándo, y
  descarga en CSV. Los textos que escribe una persona se dibujan con
  `textContent`, nunca como HTML.

**Asistente de trámites** (`templates/asistente_tramites.html` +
`static/asistente_tramites/`, rutas `/api/entornos/herramientas/asistente/*`,
planes `PLAN_ASISTENTE_TRAMITES.md` y, desde 2026-10-28,
`PLAN_ASISTENTE_TRAMITES_V2.md` V1–V10, que manda donde cambia):
- **Es una hoja de trabajo con varios trámites a la vez** (V1, V2, V8): el
  riel de la izquierda tiene «Nuevo trámite», los cuatro pasos del trámite
  abierto (el relato → lo que entendí → los datos → el veredicto) y la lista
  de los trámites tratados (los casos guardados, con su veredicto); la hoja
  al centro y la vista del afiliado fija a la derecha, en claro, como el
  constructor. **No hay cuestionario**: las doce respuestas (seis preguntadas
  y seis inferidas, más `previo`) se muestran como frases con su selector,
  y lo que el relato no aclara llega como **dudas con opciones** (si la duda
  es sobre una pregunta del catálogo, elegir una la responde) o se contesta
  con texto (`aclaraciones`, van al prompt). Guardar un trámite ya guardado
  lo actualiza (`POST /casos/{id}`), no crea otro.
- **El veredicto son seis preguntas con respuesta** (V5,
  `asistente_tramites.veredicto`, puro): ¿ya se puede importar?, ¿conviene
  terminarlo a mano?, ¿hace falta preparar algo (área, módulo, lista con
  datos)?, ¿hace falta desarrollar, de qué complejidad (alta / media /
  baja)?, ¿se completa o adjunta un formulario que ya existe?, ¿hay que
  construir antes otro formulario? Con titular y resumen. Un formulario
  previo de Colm3na es la inferida `previo` + `previo_nombre` (V4): existe
  → punto 5 (y la brecha `previo`, porque hoy no se puede exigir como
  requisito), no existe → punto 6. Un documento ajeno es un campo archivo.
- **Importar crea el tipo de trámite como BORRADOR** en el sindicato elegido
  (V6, `POST .../importar`, `main._importar_tramite`): áreas por nombre
  (`plan_importacion`: destino por defecto = el área homónima de la
  seccional con `ve_todas`, mapa por seccional, pase), encadenados primero,
  campos por `_campos_tramite_validos(..., borrador=True)`, requisitos
  saneados, código renumerado si ya existe (KE27 → KE27B); `ensayo: true`
  no escribe. Lo que no se resuelve queda listado como pendiente y el
  borrador se crea igual; se publica desde el constructor. La importación
  queda registrada en el caso (`diferencias.importaciones`) y el caso pasa a
  `aplicado`. `_sindicato_para_asistente` trae además listas cargadas y
  formularios existentes con ids (V7).
- **La IA propone, el código arma** (D1). `asistente_tramites_ia.entender`
  lee el relato y devuelve, por una herramienta con esquema cerrado, nombre,
  respuestas a las preguntas, campos y dudas; TODO pasa por
  `asistente_tramites.sanear_propuesta`, que descarta lo que no está en el
  catálogo. Circuito, instrucción, vista previa, brechas, prompt y JSON los
  arma el motor puro (`resolver`), que se llama en cada cambio de respuesta.
  Nada de lo que la herramienta afirma sobre Colm3na sale del modelo.
- **Seis preguntas, cada una con una recomendada y una respuesta libre;
  nada se pregunta dos veces** (SDN, 2026-10-18). `PREGUNTAS` son seis
  (quién inicia, quién recibe, aprobación, requisitos, cómo termina,
  cuántas veces) con `recomendada`, que queda puesta si la IA no propuso
  (`recomendadas` en la entrada) y se confirma con un clic; `nota_<clave>`
  es la respuesta libre y va al prompt. Lo demás que el motor necesita son
  `INFERIDAS` (segundo formulario, ventana, quién entrega, cupo, listado,
  tercero): las completa la IA y se corrigen en "Lo que entendí". No hay
  segundo cuestionario: `pendientes` son solo las dudas de la IA.
- **Por campo, aclaración y regla** (`aclaracion`, `regla`, `formula`,
  `funcion_nueva` en `sanear_campo`): la fórmula que compila contra el
  catálogo se exporta como validación por función real; la que no, queda
  `x_regla`; la función nueva, `x_funcion_nueva`. La IA recibe el catálogo
  de `validaciones_tramite.catalogo_funcion()` en su prompt de sistema y
  solo puede nombrar lo que existe. El resultado trae **"Prompt para
  Code"** (`prompt_para_code`): qué configurar, qué validar con qué
  función y qué función desarrollar, al lado de la instrucción.
- **"Los datos" son tarjetas, no una tabla** (2026-10-18, pedido de SDN
  con la skill `emil-design-eng`): la pregunta grande, abajo tipo /
  control / opciones / obligatorio con rótulo, y un renglón plegado
  «Aclaración y validación» que resume en chips lo escrito (aclaración,
  validar, validar con fórmula, función a desarrollar) y abierto muestra
  los cuatro campos con su rótulo. Nada se perdió, solo se plegó. El catálogo de datos y
  funciones (con qué devuelve cada uno y ejemplo) se abre debajo, con
  buscador. Se anima opacity, translate y el chevrón; nunca el alto.
- **El catálogo se compara contra el código** (D4): `test_asistente_tramites.py`
  falla si el constructor suma un tipo de campo, un ancho o un estado que el
  asistente no conoce. `BRECHAS` es la lista cerrada de lo que no existe, con
  nivel (ajuste / desarrollo), esfuerzo, salida provisoria y referencia al
  BACKLOG; **cuando una se desarrolla se saca de la lista** y deja de
  señalarse y de contarse.
- **El kit escolar es el caso dorado**: el JSON que genera el motor tiene
  que ser idéntico al del prototipo de Chat. Una diferencia a propósito se
  anota en el test.
- **Cuarto uso de IA** `asistente_tramites` (default `claude-sonnet-5`,
  `db.modelo_ia("asistente_tramites")`, columna
  `ConfiguracionPlataforma.modelo_asistente_tramites`), registrado en `UsoIA`
  con tipo `herramienta` a nombre del sindicato elegido. Sin cliente, la
  pantalla sigue a mano ("Seguir sin IA").
- **Sindicato de la lista o texto libre** (D6): con uno elegido, "Antes de
  crearlo" dice qué módulo y qué área ya existen y cuáles faltan.
- **Casos** en `CasoHerramienta` (`herramienta="asistente_tramites"`, sin
  nombres de personas), con el resultado recalculado al guardar, y la
  pestaña **Brechas**: cada brecha con cuántos casos no descartados la
  pidieron y de qué sindicatos. Es el inventario de lo que falta desarrollar.
- **Lo que ya existe no es brecha** (2026-10-16): el control «contra una
  lista» exporta una validación por función real y las respuestas de
  requisitos salen como `requisitos` del formulario (`requisitos_colm3na`);
  `duplicados` quedó solo para «por familiar o por período».
- **El formulario viene con el nombre y el CUIL de quien lo pide** (SDN,
  prueba del 2026-10-28): `campos_colm3na(..., con_solicitante=True)` pone
  adelante del principal dos campos extraídos del padrón
  (`CAMPOS_SOLICITANTE`, calculado con ingreso `sistema.afiliado.nombre` /
  `cuil`, datos nuevos de `DATOS_SISTEMA`) y descarta un campo de la IA que
  los repita; no cuentan como preguntas. **Terminar con un pago no es pagar
  desde Colm3na**: la inferida `pago_colm3na` (default no) es la única que
  dispara la brecha `pago`; lo normal es que el sindicato pague por su
  circuito y avise por el chat. Y el prompt pide una duda con opciones
  cuando el relato no dice cómo termina o quién atiende, en vez de suponer.
  En pantalla, **Guardar pide confirmación y dice qué hace**, e Importar
  ensaya antes de confirmar; debajo de los botones se lee qué hace cada uno.
- **El listado de pedidos con sus respuestas existe** (SDN, 2026-10-28:
  «no es pendiente, es un filtro más en las consultas de trámites»; y el
  29: **«ponés los filtros para todo el listado y con lo filtrado bajás a
  CSV»**). Los filtros de la bandeja de Trámites son de la tabla entera:
  nombre o CUIL, expediente, **formulario**, estado y **seccional** (solo si
  hay más de una a la vista), más la pastilla; «Descargar CSV» baja
  exactamente lo que quedó a la vista (`GET /admin/tramites/listado.csv?
  tipo_id&estado&grupo&seccional_id&q&expediente`, misma lectura de
  filtros en `filtrosTramites()`), una fila por trámite y, con un
  formulario elegido, una columna por pregunta (los archivos, con su
  nombre; sin formulario, la columna «Formulario»). No hay un formulario
  aparte para el CSV. Dentro del alcance del operador
  (`db.listado_tramites` recorta en la consulta; `db.GRUPOS_TRAMITE` son
  las pastillas) y con cada descarga registrada en `DescargaListado`
  (migraciones `d9e1b3c5a7f2` y `e2a4c6b8d0f1`, formulario en NULL = sin
  elegir). La brecha `exportar` se sacó de `BRECHAS`; «listado = sí» ya no
  es brecha y la instrucción dice de dónde se baja. Tests:
  `test_listado_tramites.py`.
- **El importador existe desde 2026-10-28** (V6; antes D7 lo postergaba):
  sigue el contrato `docs/chat/2026-10-16-contrato-importacion-tramites.md`
  salvo en dos cosas dichas: lo que falta no frena la importación (nace como
  borrador y se lista) y el sindicato sale del caso, no de la sesión.
- Tests: `test_asistente_tramites.py` (motor), `test_asistente_tramites_api.py`
  (rutas e IA simulada), `test_asistente_tramites_v2.py` (pantalla),
  `test_asistente_importar.py` (veredicto e importador sobre un sindicato
  con la estructura de La Bancaria) y el robot
  `e2e/test_robot_asistente_tramites.py`.

**Laboratorio de modelos** (`templates/laboratorio_modelos.html`, rutas
`/api/entornos/herramientas/laboratorio/*`, motor `laboratorio_modelos.py`,
ficha `docs/LABORATORIO_MODELOS.md`; 2026-10-29, pedido de SDN):
- **Es el banco de pruebas de `/plataforma`, aislado y abierto a otros
  proveedores**: el mismo archivo leído por Claude, Kimi (Moonshot) y Qwen
  (Alibaba) con el **mismo prompt** de `extractor.py`, lado a lado, con
  tokens, tiempo y costo de lista, y la tabla línea por línea. No cambia el
  modelo de ningún uso de la app.
- **Un proveedor es una entrada en `data/laboratorio_modelos.json`**, no
  código (formato OpenAI, `base_url`, `variable` de la clave, `extra`, y sus
  dialectos: `quitar` saca del pedido lo que rechaza, `tope_salida` renombra
  el tope de tokens). **OpenAI entró el 2026-10-29** con los cuatro GPT
  vigentes (6.1 Sol, 6.1 Terra, 6 Luna, 6 Astra): todos razonan, piden
  `max_completion_tokens` y no aceptan `temperature`; van con
  `reasoning_effort: low` porque `none` devuelve 400 en Chat Completions.
  Anthropic no está ahí: sale de `precios_ia`. **La clave se pega en la
  misma pantalla** y se guarda en `ConfiguracionPlataforma.claves_laboratorio`
  (migración `a1b2c3d4e5f6`; solo evaluación; una variable de entorno con el
  mismo nombre manda y ahí no se edita). Sin clave, el modelo se ve pero no se
  puede elegir.
- **Cada corrida es un ensayo** (`CasoHerramienta`, `herramienta=
  "laboratorio"`) **sin identidad** (nombre, CUIL y legajo se borran antes
  de guardar), con estados, CSV y el **resumen por modelo** (ensayos,
  leídos, tiempo mediano, costo promedio, coincidencia con la referencia:
  medida de acuerdo, no de verdad).
- **Las lecturas de Anthropic se registran en UsoIA como `prueba`**; las de
  otros proveedores no (UsoIA es el consumo de Anthropic).
- **Tapar antes de mandar** viene tildado si el enmascarado está prendido;
  `MOCK_EXTRACTOR=1` se avisa en rojo (los Claude no llaman a la API).
- **El progreso se ve en vivo** (2026-10-29): `POST .../correr-en-vivo`
  transmite NDJSON (`inicio`, un `modelo` por cada uno que termina, `fin`)
  desde el mismo generador que `/correr`; la pantalla muestra aro, reloj y
  barra por modelo. **Un modelo que no vuelve no deja sin resultado a los
  demás** (SDN, 2026-10-29): tope `LABORATORIO_LIMITE_S` por modelo (queda
  «no terminó»), botón **Detener** por modelo (`POST .../correr/{rid}/detener`,
  corridas en memoria del proceso) y reintento ante 429 del proveedor
  (`REINTENTOS_429`, Qwen limita pedidos en paralelo en el nivel gratis).
  **La referencia es el modelo de producción** (2026-10-29): el que hoy lee
  recibos en la app (`db.modelo_ia("recibos")`, elegible en /plataforma;
  Sonnet 4.6 es solo el default), marcado «producción hoy» y tildado de
  entrada; el servidor lo ordena primero. Si no está elegido, el primero
  que contestó. **Y la referencia no es la verdad**: Cuando los demás (dos o más) coinciden entre sí y ella se aparta,
  la fila y el campo se marcan `ref_sola` (ámbar, «los demás coinciden») y
  el análisis dice que la sospechosa es la referencia; con dos modelos no se
  marca nada. Y `extractor.comparar_lineas` empareja en TRES pasadas (código,
  descripción, sección + importe si la pareja es única).
  **El signo solo se SEÑALA en ámbar (±), nunca en rojo**:
  en las líneas (`celdas[].signo`, `lineas.signos`) y en los totales del
  resumen (se comparan en valor absoluto); la app usa el valor absoluto.
  **«Qué implica» habla SOLO del impacto en el sistema** (SDN, 2026-10-29:
  sin análisis de precios ni tiempos): `laboratorio_modelos.analisis` abre
  con el veredicto «Impacto en el sistema: NINGUNO / SÍ» y sigue con qué
  cambiaría en la validación (quién falló, totales/período/CUIT distintos,
  cada línea distinta por código, la referencia sola, el verificador) y el
  que más se aparta (resumen + líneas, sin `ref_sola` ni signo; nadie si
  nadie, todos en empate). Confianza y Formato no impactan. Determinista,
  en el resultado y en cada ensayo guardado.
- Tests: `test_laboratorio_modelos.py` (la llamada se simula en `_post`).

**Mesa de implementación, en corto «XS TIK»** (`implementacion.py`, `templates/impl_*.html`,
`static/implementacion/`; `PLAN_IMPLEMENTACION.md` I1–I14, contrato
`docs/implementacion/API.md`, informes `docs/implementacion/QA-*.md`;
2026-11-14):
- **Dos puertas** (I1, I2): el equipo, con su usuario nominal de plataforma,
  por `/entornos` → Implementación; el sindicato por `/implementacion`, con
  **usuarios propios** (`ImplUsuario`, mail + clave transitoria que se cambia
  en el primer ingreso; cookie `sesion_implementacion` en `COOKIES_POR_ROL`).
  `main._actor_impl` es la única puerta: el sindicato alcanza SOLO su
  proyecto y un id ajeno es **404**, nunca 403. Todo es 404 en demo.
- **Vive en Pruebas con datos reales** (I3, decisión de SDN): las tablas
  `impl*` (`db.IMPL_TABLAS`) no las toca `clonar_demo_a_pruebas.py` ni el
  borrado de un sindicato, y sus migraciones son idempotentes (la marca de
  Alembic sí se clona). Un test falla si aparece una tabla `impl` nueva sin
  excluir. `exportar.zip` (solo equipo) es el resguardo.
- **Un proyecto por sindicato** (I4), que puede no tener sindicato de
  Colm3na asociado: la implementación empieza antes del alta.
- **Seis tipos, un flujo** (Abierta → En curso → Respondida → Cerrada,
  Reabrir). Responder y cambiar de estado es un solo acto. **Una aprobación
  la resuelve solo el lado que NO la pidió** y resuelta es inmutable. Un
  aviso nace cerrado y solo registra quién lo leyó. `acciones` lo calcula el
  servidor (`implementacion.acciones_de`): la pantalla no decide permisos.
- **Notas «solo equipo»** (I8): el filtro va EN LA CONSULTA; para el
  sindicato no viajan la nota, sus archivos, sus eventos ni sus relaciones.
  Lo interno se numera aparte (`PE0001-N1`, `AI000001`, I15): la serie que
  ve el sindicato no tiene saltos.
- **Archivos** (I5): hasta 5 por envío, 20 MB cada uno, bytes en la base;
  son documentos y no pasan por `imagenes.achicar` (excepción declarada).
  Con «datos personales» los bajan solo el equipo y quien los subió; toda
  descarga queda registrada; borrar deja la constancia. Siempre salen como
  descarga. Una ruta con archivos **autoriza antes de leer el cuerpo**
  (`_impl_formulario`).
- **Todo tiene código** (I12–I14): un contador por tipo y proyecto
  (`ImplContador`, `FOR UPDATE`); nombrar un código en un texto deja la
  relación (`ImplRelacion`) y «Responder con…» vincula la tarjeta nueva y sus
  archivos. La API manda `refs`, nunca HTML. `buscar?codigo=` contesta el
  mismo 404 para inexistente, ajeno e interno.
- **Avisos solo por mail** (I6), a quien tiene que responder: código, título
  y enlace armado con la URL del entorno (nunca el `Host`), sin el texto ni
  archivos. Freno de 30 envíos por 10 minutos por usuario del sindicato.
- **Diseño** (I10, I11): dirección B, «sala de mando» en fondo claro; la
  vista por defecto es «Mis pendientes» y **no se usa «me toca / te toca»**.
- **Una ruta que lee el cuerpo a mano usa SIEMPRE el mismo `request`**
  (2026-11-15): con Sentry prendido (Pruebas y Demo, no local ni el CI) su
  integración puede leer el cuerpo antes que la ruta; un `Request` nuevo
  espera para siempre. Sentry va con `max_request_body_size="never"`.
  `test_implementacion_sentry.py` corre la API con Sentry prendido desde el
  arranque, en otro proceso y con tope de tiempo.
- **El plan tiene fechas por fase y una proyección semana por semana**
  (2026-11-26, Plataforma 0.77.01, I18): `ImplEtapa.fecha_desde`/`fecha_hasta`
  (ISO, NULL = sin fecha) y `ImplProyecto.fechas_acordadas` (False =
  «Fechas tentativas»). La proyección la arma el servidor
  (`implementacion.calendario`, puro; «hoy» de `fechas.py`) y viaja en
  `GET plan`; la ven los dos lados. Solo el equipo las cambia, todas juntas y
  todo o nada (`POST plan/fechas`, `db.impl_fechar_plan`): ISO estricto, años
  2000 a 2099 y como mucho `MAX_SEMANAS_PLAN` (260) de punta a punta.
  «Mover también las fases siguientes» es del navegador. La semilla de La
  Bancaria trae fechas tentativas (`cargar_implementacion_bancaria.py
  --fechas` las pone solo donde no hay).
- **El equipo puede editar una tarjeta; lo que había queda registrado** (I19,
  2026-11-26, Plataforma 0.79.01): `POST tarjetas/{tid}/editar`
  (`db.impl_editar_tarjeta`) cambia título, texto del planteo, fase, hito y
  fecha límite. Solo el equipo (sindicato 403); nunca el tipo (el código no
  cambia), el estado ni el responsable; una aprobación resuelta da 409. Cada
  edición deja UN evento inmutable con quién, cuándo y antes/después por
  campo (`ImplEvento.detalle`), que ven los dos lados; sin cambios no hay
  evento. Las menciones de código se recalculan. `acciones.editar` y
  `editada` los calcula el servidor. El historial se lee en castellano, sin
  la clave técnica de la acción y con el código de la tarjeta. Al crear, una
  fecha límite anterior al `hoy` del servidor (`resumen.hoy`) avisa y no
  bloquea.
- Tests: `test_implementacion.py` (motor), `_db`, `_acceso`, `_api`,
  `_codigos`, `_editar`, `_pantalla`, `_sentry` y `_qa` (los del QA independiente).

**Fiesta SUPARA** (`fiesta.py`, `mercadopago.py`, `templates/fiesta_*.html`,
`static/fiesta/`, `static/vendor/jsqr/`; `PLAN_FIESTA.md` D1–D10, guía
`docs/FIESTA.md`; 2026-11-12):
- **No es parte de Colm3na**: padrón propio (`FiestaPadron`, legajo + DNI),
  cuentas propias (`FiestaOperador`), cookies propias (`sesion_fiesta`,
  `sesion_fiesta_op` en `COOKIES_POR_ROL`). Las páginas del afiliado y el
  webhook son públicas (sin PIN): el afiliado y MercadoPago no tienen pase.
  La tarjeta de Herramientas (con pase) tiene el **arranque**: crear el
  evento y el primer admin.
- **Una reserva es una entrada con N personas** (no nominal), con `token`
  opaco; el QR lleva `/fiesta/e/{token}?k=<código efímero de qr.py>` y la
  puerta lo valida con `verificar_codigo_efimero`. Una cortesía es una
  reserva `tipo="cortesia"` pagada en $ 0.
- **El cobro lo hace el servidor con las credenciales del sindicato**: el
  afiliado se redirige al `init_point`; el pago se confirma SOLO por el
  webhook (o el simulado, mismo camino `_fiesta_procesar_pago`), nunca por
  la `back_url`. Colm3na no cobra comisión ni toca fondos.
- **Nunca se pierde un pago**: aprobado sobre una vencida o una anulada →
  pagada (+ `sobrecupo` si supera el tope, y una nota); un segundo aprobado
  sobre una ya pagada no cambia nada y deja la nota «Pago duplicado …:
  devolver desde MercadoPago». El monto tiene que coincidir con `importe`.
- Lo que sale del tope: pendientes vigentes + pagadas; vencidas y anuladas
  no. Anular desde el panel solo una pendiente o una cortesía; un pago hecho
  se devuelve desde MercadoPago.

**Convenio y escalas** (`templates/convenio_escalas.html`,
`static/convenio_escalas.js`, rutas `/api/entornos/herramientas/escalas/*`;
`PLAN_CONVENIO_ESCALAS.md` D1–D30, donde D13 a D30 mandan sobre D1 a D12;
2026-11-16, Plataforma 0.73.01):
- **Dónde vive**: `/entornos/herramientas/convenio-escalas`, misma puerta que
  las otras herramientas (`_exigir_pase` en la página, `_exigir_herramientas` en
  la API, 404 en demo). No toca `/app`, Tu recibo, `/app/convenio` ni la
  Calculadora. Tres vistas: Escala vigente, Convenio y la vista de estado.
- **Se ve como la app del afiliado** (D13): con la marca de La Bancaria de la
  base de Pruebas y el afiliado de prueba (27999999994), vía `db.marca_sindicato`
  / `db.apariencia_de`; sin La Bancaria cae a Colm3na. Un selector (`?tema=` y
  `?paleta=`, no guarda nada) prueba las cuatro combinaciones de modelo y
  paleta. Hojas `static/temas/{laguna,noticiero}-escalas.css`.
- **Es una consulta, no un control** (D4, D14, D15, D25): ningún total, ninguna
  suma, ningún veredicto ni semáforo, no compara con ningún recibo ni importe
  tipeado, y el texto fijo de alcance siempre visible. **No hay lista de palabras
  prohibidas** (D14: «control» se usa donde corresponde); lo que se exige es el
  tono y el alcance. **No hay salida hacia Tu recibo** (D25).
- **Toda cifra lleva su etiqueta** (D5): **Publicado** (período, fecha de
  publicación y enlace al PDF) o **Referencia**. Evolución (D7): un solo valor de
  la categoría elegida (el conformado; el básico en un cargo jerárquico, D22),
  solo meses con grilla publicada.
- **ROE** (D16): por defecto el valor mensual del comunicado, **Referencia**;
  si la persona carga el tramo de su banco, el valor de la tabla para ese tramo,
  también Referencia. El sistema no sabe la banda del banco.
- **La selección vive en el navegador** (D6, tilde «Recordar mi selección»); una
  guardada que la grilla nueva ya no admite se descarta. Dónde se guarda en la
  app es del pase (D12).
- **Grillas en la base, por convenio** (D8, D17): `GrillaSalarial` (genérica,
  columna `convenio`, hoy `cct-18-75`; estados `publicada`, `retenida`,
  `reemplazada`, `descartada`; una sola publicada por convenio y período, lo
  fuerza un índice único parcial), migración `a5c8e1f3b7d2`. El archivo de
  `data/` es la semilla (`db.sembrar_grillas`). `grilla_bancaria.py` sigue puro
  y recibe las publicadas por `registrar()`; la Calculadora da lo mismo que antes
  (`test_grillas_base*.py`). **JSONB no conserva el orden de las claves**: todo
  lo que se muestra (ramas, títulos, zonas, jerarquías) se ordena explícito
  (`grilla_bancaria._con_orden`); nunca se confía en el orden que vuelve de la base.
- **Actualización automática** (D9, D18–D20): `escalas_proceso.pasada` busca en
  labancaria.org (`escalas_fuente`: la nota de grillas y el comunicado del mismo
  mes, el período es el MES del comunicado), lee el PDF **dos veces** en
  llamadas independientes (`escalas_lectura`, una por rama y una de adicionales,
  ROE y Día del Bancario; un importe que no leyó va vacío, nunca adivinado), corre los seis
  controles (`escalas_controles`, puro: C1 estructura, C2 doble lectura, C3 anclas
  del comunicado, C4 factor único, C5 coherencia interna, C6 período) y **publica
  sola si pasan todos o queda `retenida` con el detalle**, avisando por Telegram
  en los dos casos. La vigente sigue siendo la anterior hasta que se resuelve.
  **Todas las tolerancias de importe son de $ 10** (D30, `TOLERANCIA_PESOS`:
  anclas, factor único, topes del ROE y coherencia interna); el factor del mes
  se sigue midiendo al centavo y la doble lectura sigue exacta. Límite sabido:
  un corrimiento de hasta $ 10 por celda puede acumularse mes a mes en lo que
  el comunicado no ancla (medido: $ 121 en 12 meses).
  **Un trimestre de conectividad vencido puede faltar en el PDF** y la grilla
  nueva lo conserva de la anterior, dicho en la nota (D27).
  **La lectura nunca fuerza la herramienta** (`tool_choice` va en `auto` con
  esquema estricto: Sonnet 5.5 rechaza `any`/`tool`) y **el esquema estricto no
  pasa de 16 campos anulables** (`escalas_lectura.LIMITE_UNIONES`, con test).
  **Una celda de importe tapada se completa por cálculo** (D28: como mucho 2
  por grilla, vigente × factor del mes, todo lo demás en verde, compatible con
  la lectura parcial `*_parcial` si la hay; un conformado solo con lectura
  parcial; queda marcada «calculada» en la nota, el aviso y la vista) y **los
  comentarios de la IA no retienen** (D29: se guardan y se muestran; los
  defectos de la respuesta sí retienen).
  **Un trimestre nuevo de conectividad retiene siempre**
  (`RETENER_TRIMESTRE_NUEVO_DE_CONECTIVIDAD`): no escala con el factor del mes y
  no hay contra qué compararla.
- **No gasta IA de más**: una nota con grilla de cualquier estado o que agotó
  sus intentos no se vuelve a leer (reclamo con INSERT condicional), un salto de
  período no se lee, y dos instancias no publican dos veces.
- **El hilo es solo de Pruebas con `ESCALAS_AUTO=1`** (pasadas a `ESCALAS_HORAS`,
  default 10:00 y 16:00 de Buenos Aires; si el día 21 no hay grilla del mes, avisa
  una vez). Nunca tumba el arranque. Mientras hay un comunicado nuevo sin grilla
  publicada, la consulta lo dice («Hay una actualización publicada el dd/mm. La
  estamos cargando.»).
- **Vista de estado para el equipo** (D23): `/entornos/herramientas/convenio-escalas/estado`
  (fondo claro, `static/escalas_estado.css`; se abre desde la tarjeta de
  Herramientas): resumen en lenguaje llano (escala vigente, si hay algo para
  hacer, proceso diario), las retenidas primero con el porqué y el campo para
  cargar el valor, los seis controles con nombre y explicación en castellano
  (nunca «C1…C6» a secas ni rutas técnicas a la vista), historial y su detalle
  por control, «Buscar ahora», ensayo de lectura contra una grilla ya publicada
  (sin publicar nada), corregir celdas de una retenida y volver a controlar,
  publicar o descartar con registro de quién y cuándo. Cuando el sindicato
  apruebe y la herramienta pase a la app, esa página se muda al menú de `/admin`
  con permiso propio: se construyó para que sea mover la página.
- **Vista Convenio, segunda versión** (D31 a D37, 2026-11-17, Plataforma 0.74.01;
  SDN: el buscador sin IA «no es muy útil»). Arriba **«Preguntale al convenio»**
  y debajo las **preguntas frecuentes** por tema; el texto literal de cada
  artículo (`data/convenios/cct-18-75.json`) queda como destino de las citas y en
  un índice plegado. Se sacaron el buscador por palabra y las tarjetas por
  situación.
  - **Preguntas frecuentes** (`convenio_faq.py`, puro; `data/convenios/cct-18-75-faq.json`,
    119 preguntas en 12 temas; **solo las que tienen respuesta concreta por
    convenio o por ley** (D40, SDN 2026-11-17: las 32 sin respuesta o dudosas
    están en `cct-18-75-faq-retiradas.json`, que la app no carga, para que las
    complete el sindicato; ni la pantalla ni la IA dicen lo que el convenio «no
    trata»): cada una **abre con `en_corto`, la respuesta
    directa** (D38, Plataforma 0.74.02: SDN rechazó las que abrían con «el
    convenio no lo trata»), y debajo, solo si tienen contenido, `respuesta`
    (SOLO lo que dice el convenio, con sus artículos), `segun_ley` (con sus
    `normas`) y `por_banco` (acuerdos de La Bancaria con bancos puntuales, con
    `fuentes_banco`; salen de notas del sindicato y prensa, no de las actas);
    nunca mezclados ni con importes. **El estatuto bancario (Ley 12.637, Dto.
    20.268/46) está derogado por la Ley 22.425** (D39): en bancos privados rige
    la LCT y las vacaciones son la tabla del art. 150 con la mejora del art. 48 d). **Nacen todas `sin_revisar`: las cura el
    sindicato**; `nota_curador` (no viaja al afiliado; sí a `frecuentes/curado`)
    lleva la duda concreta. La ley se verificó contra el texto vigente al
    2026-11-16 (LCT con la reforma de la Ley 27.802): si la ley cambia, hay que
    volver a verificar. El cargador descarta y reporta lo mal formado.
  - **Curado desde una pantalla** (D41, 2026-11-18, Plataforma 0.75.01):
    `/entornos/herramientas/convenio-escalas/preguntas` (`templates/escalas_preguntas.html`,
    `static/escalas_preguntas.js`; rutas `.../escalas/curado*`). **Las preguntas
    viven en la base** (`PreguntaFrecuente`, migración `d8f2b4a6c0e1`); los dos
    archivos de `data/convenios/` son solo la SEMILLA y `convenio_faq.py` sigue
    puro: recibe las vigentes por `registrar()` y la app refresca por un sello
    en cada pedido. Estados `sin_revisar` / `revisada` / `retirada`; el afiliado
    y la IA nunca ven una retirada. Cada cambio queda en
    `PreguntaFrecuenteCambio` (quién, cuándo, antes y después) y se puede volver
    a una versión. Guardar con una `version` vieja da 409 (no se pisa a otro).
    Topes del conjunto: `convenio_faq.TOPE_PROMPT_CARACTERES` (200.000) y
    `TOPE_PREGUNTAS` (400), para que el prompt de la IA no pase de 100.000
    tokens. El curado rechaza lo que la IA no podría repetir (enlaces, marcas de
    formato, caracteres invisibles) y enlaces de norma con host engañoso. Límite
    sabido: acepta cifras que la IA trata como importe (12,50 %, 10.000
    afiliados); esa respuesta cae en la fija. Los temas no se editan desde la
    pantalla. Tests: `test_convenio_curado.py`, `_pantalla` y `_qa`.
  - **Consulta con IA** (`consulta_convenio_ia.py`, separada del piloto RAG:
    no toca `rag.py` ni `/app/convenio`): `claude-haiku-5-5` como constante del
    módulo, **fuera de `precios_ia.USOS` y de `/plataforma` hasta que SDN decida
    seguir**. El modelo recibe el convenio entero y las frecuentes (con caché),
    una pregunta por vez, sin historial, de 3 a 300 caracteres, y contesta por
    una herramienta de esquema cerrado. **Lo que no pasa `validar` recibe la
    respuesta FIJA que escribe el servidor** («Eso no lo puedo responder con el
    convenio. Envianos tu consulta particular o consultá a tu delegado.»): sin
    cita que exista, con enlaces, contactos, importes, marcas de formato, otro
    alfabeto, texto de las reglas o una norma que no está en las fuentes. Tope
    por IP y por hora (`CONVENIO_IA_TOPE`, 30) más uno global por proceso. Cada
    llamada queda en `UsoIA` (tipo `herramienta`) y cada pregunta en
    `PreguntaConvenio`, **sin identidad**; «Enviar mi consulta» la marca para el
    equipo, que la ve en la vista de estado. Límite sabido: la forma no frena
    una afirmación falsa bien citada ni un veredicto personal sin marcas; ahí
    la defensa es el prompt y la cita a la vista.
- **Quinto uso de IA** `grilla_salarial` (`precios_ia.USOS`, default
  `claude-sonnet-5-5`, `db.modelo_ia("grilla_salarial")`, columna
  `ConfiguracionPlataforma.modelo_grilla_salarial`, migración `b6d9e2a4c8f1`),
  elegible en `/plataforma` → Uso de IA y registrado en `UsoIA`, también cuando la
  respuesta viene mal formada. Antes de bajar de modelo hay que repetir el ensayo
  de lectura contra una grilla publicada. La tabla `EscalaNovedad` (notas vistas)
  está en el inventario de `regularizar_cuit.py`.
- Tests: `test_convenio_faq.py`, `test_consulta_convenio_ia.py`,
  `test_convenio_v2_qa.py` (ataques), `test_grillas_base.py` y `_qa`, `test_consulta_escalas.py`,
  `test_convenio_fichas.py`, `test_convenio_escalas_pantalla.py` y `_qa`,
  `test_escalas_fuente.py` (con las respuestas reales de `fixtures/escalas/`),
  `_controles` (grillas adulteradas a propósito), `_lectura`, `_proceso` y `_qa`.
  Guía para quien valide: `docs/GUIA_CONVENIO_ESCALAS.md`.

## Planes de Render desde la app (solapa "Planes" de `/entornos`)

Sube y baja el plan del servicio web y de Postgres, ahora o en un horario
fijo. Existe porque el tráfico de esta app es muy desparejo (días de
liquidación contra fines de semana con veinte veces menos gente) y Render
prorratea por segundo: tener el plan grande solo las horas que hace falta es
plata real. Antes se hacía a mano en la consola de Render.

**Solo en Pruebas.** Cambiar de plan reinicia el web y deja la base cerca de
un minuto devolviendo error; en Demo la solapa aparece deshabilitada y las
rutas rechazan el intento aunque se las llame a mano.

- `actualizar_planes_render.py` → `data/render_planes.json`: el catálogo con
  precios, leído de render.com/pricing. **Ningún precio está escrito a
  mano**, y el archivo guarda la fecha de lectura, que la pantalla muestra.
  Si Render cambia el maquetado, el script falla y deja el JSON anterior
  intacto en vez de inventar. Para refrescarlo: `python actualizar_planes_render.py`.
- `render_planes.py`: carga ese catálogo y le da formato. `workers_para()`
  traduce plan → `--workers` (uno por núcleo).
- `render_admin.py`: `estado_planes()`, `aplicar_plan_web()`,
  `aplicar_plan_db()`. **Al bajar de plan los workers bajan primero; al
  subir, después** — el estado intermedio "muchos workers sobre poca CPU" es
  la peor combinación medida en todo el informe de carga (test 2).
- `planificador.py`: hilo que aplica las reglas semanales. Corre adentro de
  la app y no en un Cron Job de Render (un servicio más que se factura,
  justo lo que se quiere ahorrar). Contrapartida dicha en la pantalla: si el
  web está caído a esa hora, ese disparo se pierde; hay 10 minutos de
  gracia para cubrir un reinicio. Seguro con varias instancias: el reclamo
  de cada regla es un UPDATE condicional (`db.reclamar_plan_programado`).
- Tablas `PlanProgramado` y `CambioPlan` (migración `c5f1a2d70b39`). La
  bitácora importa: para las bases de datos Render **no expone historial de
  planes**, así que sin ella no habría cómo saber por qué cambió el gasto.
- Tests: `test_planes_render.py` (24, sin tocar la API real).

## Costo de la IA y cambio de modelo (solapa "Uso de IA" de `/plataforma`)

Tres sub-pestañas: **Consumo y costo** (una fila por llamada, con costo en
dólares, duración y fecha), **Modelos** (qué modelo usa cada uso) y **Banco
de pruebas** (el mismo recibo leído por varios modelos, lado a lado).
Detalle completo en HISTORIAL.md. Reglas vigentes:

- **`UsoIA` guarda el PRECIO, no el costo.** Las columnas nuevas son
  `precio_entrada`/`precio_salida` (USD por millón de tokens vigentes en ese
  momento) y `duracion_ms`; el costo se calcula al mostrarlo. Es "hechos, no
  derivados": **actualizar la lista de precios no reescribe el gasto de los
  meses anteriores**. El precio lo copia `db.registrar_uso_ia()` adentro, no
  quien llama, para que ningún punto de registro pueda olvidarse.
- **Cero y "no sé" no son lo mismo.** Una fila sin precio congelado (anterior
  a la migración) se muestra ESTIMADA con los precios de hoy y marcada; un
  modelo fuera del catálogo muestra "—". Nunca "US$ 0,00".
- **Los precios van con fecha de lectura.** `data/precios_ia.json` se copia a
  mano de la página de precios de la API de Anthropic
  (platform.claude.com/docs/en/about-claude/pricing; no hay scraper, a
  diferencia de `render_planes.py`) y la pantalla muestra el `leido` al pie.
  Última lectura: 2026-10-11, cuando entraron Fable 5.1, Opus 5.5, Sonnet 5.5
  y Haiku 5.5 (este último tiene precio escalonado: el del catálogo vale hasta
  100.000 tokens de entrada por pedido, que ningún uso de la app supera).
- **El listado cubre los TRES tipos de lectura de recibos** (recibo, aportes,
  aprendizaje) más `prueba`. El bot del convenio y el Asistente **no**
  registran acá (decisión de Sd, 2026-09-13): el total es el gasto de lectura
  de recibos, no el gasto de IA de toda la plataforma.
- **La duración se mide pegada a `client.messages.create`**, no al request:
  convertir un PDF tarda lo mismo con cualquier modelo y arruinaría la
  comparación.
- **Una lectura con `MOCK_EXTRACTOR=1` no aporta costo NI tiempo.** Pruebas
  quedó con el mock prendido de los tests de carga (`carga/README.md`): esas
  filas no llamaron a la API, no tienen tokens, y sus "15 s" son
  `MOCK_EXTRACTOR_LATENCIA`, no una medición. Se muestran como
  "mock — no hubo llamada a la API", con costo y tiempo en "—", y quedan
  afuera del promedio y del tiempo mediano.
- **Un modelo fuera del catálogo no se guarda** (`db.set_modelos_ia` deja el
  uso como estaba): un id mal escrito fallaría con un 400 de la API en la
  pantalla del trabajador, no en el panel.
- **El banco de pruebas gasta créditos y lo registra** (tipo `prueba`, sin
  sindicato): si no lo registrara, usar la pantalla haría que el total dejara
  de ser el gasto real. Corre los modelos en paralelo y un modelo que falla
  no tumba la comparación.
- **El archivo se prepara UNA vez** (`extractor.preparar_imagen`) y las N
  llamadas comparten la misma imagen: convertir el PDF es lo único caro en
  CPU y memoria del camino, y Pruebas corre con medio núcleo, 512 MB y un
  worker. Un archivo ilegible falla ahí, antes de gastar un crédito.
- **`extractor.MAX_TOKENS` = 8.000, y no se baja.** Estaba en 2.000 y el JSON
  de un recibo de 17 líneas mide ~1.790: el modelo de producción pasaba al
  89% del tope y los que razonan por default (Opus 5, Sonnet 5) lo cruzaban y
  devolvían un JSON cortado. El tope no se paga, se paga lo generado. Esos
  dos, y los cuatro de la generación siguiente (Opus 5.5, Sonnet 5.5, Haiku
  5.5 y Fable 5.1, que razonan siempre o por defecto), van con `effort: low`
  (`extractor.MODELOS_QUE_RAZONAN`); a los que no razonan por default no se
  les toca la llamada. **Un modelo nuevo en el catálogo obliga a decidir**:
  `test_precios_ia.py` falla si no está en esa lista ni en la de los que no
  razonan. Una lectura que el modelo declina (`stop_reason: refusal`) se
  explica como tal, no como "JSON inválido".
- **El banco de pruebas compara LÍNEA POR LÍNEA, no solo los totales**
  (`extractor.comparar_lineas`). Dos modelos pueden coincidir en el neto y
  clasificar distinto una línea, y ese campo (`lineas[].tipo`) alimenta la
  retención sindical y con ella el tope del 2% del art. 133: coincidir en el
  total no es leer lo mismo. Las líneas se emparejan en **dos pasadas** —
  primero por código, después por descripción normalizada sobre lo que
  sobró—, **nunca por posición**. La segunda pasada existe por un caso real:
  un modelo leyó `128-001` donde los otros tres leyeron `126-001`, y por
  código solo esa única línea salía como dos filas sin mostrar el dígito mal
  leído. Un código o un importe distinto se nombra en la celda.
- **CUIL y CUIT se comparan normalizados y se muestran crudos.** Un modelo
  puede devolver `30-44464097-5` y otro `30444640975`: es el mismo CUIT y la
  app lo normaliza en los cuatro lugares donde lo usa, así que marcarlo en
  rojo sería gritar por algo que no cambia nada. El rojo se reserva para lo
  que de verdad difiere (`extractor._dato`, campo `comparar`).
- **Una lectura que la API contestó pero no se pudo interpretar YA se pagó.**
  `extractor.ErrorLectura` se lleva el `uso` adentro y
  `main._registrar_uso_fallido` lo guarda, en las tres rutas de lectura y en
  el banco de pruebas. Si no, el intento fallido desaparece del panel de
  costos, que es justo donde interesa verlo.
- Lo que NO cambia con el selector: el OCR de un convenio escaneado (`rag.py`
  al indexar) sigue con `extractor.MODELO`.
- Tests: `test_precios_ia.py` (18). Uno es fail-closed y hay que respetarlo:
  los `default` de `precios_ia.USOS` tienen que ser las constantes de los
  tres módulos.

## Listas del sindicato (pestaña Listas de `/admin`)

Bloque 1 de `PLAN_LISTAS_VALIDACIONES.md` (2026-10-16). Lo que el sindicato
tiene en sus planillas y Colm3na no, cargado por CSV para que las
validaciones de Trámites lo consulten. Reglas vigentes:

- **Plantillas tipadas sobre una tabla genérica** (D1): `listas.PLANTILLAS`
  declara columnas con tipo (cuil / dni / texto / fecha) y claves de
  búsqueda; la primera clave es SIEMPRE el CUIL del afiliado. Una plantilla
  nueva es una entrada ahí, no un modelo nuevo (`ListaSindicato` +
  `FilaLista`, datos en JSONB, índice por claves).
- **El parseo es puro y único** (`listas.parsear_csv`): el ensayo y la carga
  lo comparten, así lo que el ensayo muestra es exactamente lo que la carga
  escribe. El CUIL se exige con módulo 11 porque acá NACE; las fechas entran
  como AAAA-MM-DD o DD/MM/AAAA y se guardan ISO. Hechos, no derivados.
- **Ensayo y reemplazo entero** (D5): sin `confirmar` no se escribe nada;
  con `confirmar`, las filas válidas reemplazan la lista entera (misma
  plantilla + nombre + seccional) en una transacción. Las filas con error
  quedan afuera y se informan con su línea.
- **Permiso `listas`** (grupo Padrón, sin módulo): lo tienen los dos roles de
  administrador, se puede dar a un área. Un Admin de Seccional carga y ve
  solo las de su seccional; una lista para todo el sindicato la carga el
  administrador general. El recorte va EN LA CONSULTA.
- `db.buscar_en_lista(sid, plantilla, cuil, clave2, seccional_id)` es la
  puerta que van a usar las validaciones de fuente `funcion` (bloque 3).
- **Las dos fechas del padrón** (bloque 2, D4): `Trabajador.fecha_afiliacion`
  es del empadronamiento y la escribe solo el sindicato (alta, edición,
  carga masiva: columna 12); `CuentaTrabajador.fecha_nacimiento` es de la
  persona (registro, perfil, y Trabajadores solo si el padrón responde por
  la cuenta). Texto ISO, NULL = no se cargó; hechos, no derivados. Toda
  fecha de formulario pasa por `main._fecha_formulario`: en blanco, ISO o
  rechazo en la puerta (`err=fecha` / línea omitida / 400 / `error=fecha`).
  En blanco borra donde la persona ve el valor (edición, perfil) y no toca
  donde no lo ve (alta, masiva, registro).
- Tests: `test_listas.py`, `test_fechas_padron.py`.

## Validaciones en formularios de Trámites
Capa de validaciones acordada 2026-09-01, cuatro fuentes: `fija` (valor
prefijado), `lista` (datos del admin), `sistema` (padrón/recibos), `externa`
(API catalogada). **Fase 1 HECHA** (fija + consistencia entre dos campos);
**fases 2 y 3 HECHAS como la fuente `funcion`** (2026-10-16,
`PLAN_LISTAS_VALIDACIONES.md` bloque 3; detalle en HISTORIAL, "Validaciones
por función en Trámites"); la 4 (externa) sigue en BACKLOG.md. Reglas vigentes:

- **Ingreso y validación, por separado** (2026-10-18): ver la decisión en
  "Decisiones tomadas". El constructor es una **hoja de trabajo**
  (2026-10-19, dirección A de los mockups de Impeccable, elegida por SDN):
  riel de pasos a la izquierda con el estado de cada uno (El trámite, Quién
  lo recibe, Los campos, Validar antes de abrir), la hoja al centro sobre un
  área cuadriculada y la vista del afiliado fija a la derecha; se sale del
  ancho del panel (`.ct-ancho`). Los campos son **filas de una tabla con un
  solo campo abierto a la vez**: el editor con sus tres pasos (El dato,
  Ingreso: Lo carga el afiliado / Extraer / Calcular, Validación:
  «+ Validar…») se despliega debajo de la fila tocada. **Borrador**
  (`TipoTramite.borrador`, `accion=borrador`): se guarda sin exigir campos
  ni área y conservando los campos sin etiqueta, inactivo y marcado; el
  afiliado no lo ve; "Publicar" exige todo. Es una marca aparte de `activo`. **Ninguna explicación a la vista**: viven en un
  «?» (`.ct-help`, `data-ayuda`) que abre un globo al pasar el mouse y queda
  fijo con un clic (`#ct-tip`, delegado en `document`). Un texto de ayuda
  nuevo en esta pantalla va ahí, nunca en un `muted` siempre visible. Lo
  guardado no cambió.
- **Fuente `funcion`** (`origen` lista o sistema): busca una fila de una
  lista del sindicato o un dato del padrón y compara, o evalúa una fórmula
  escrita como las Reglas (`campo.*`, `lista.*`, `sistema.afiliado.*`, `y`/`o`/`no`,
  nueve funciones cerradas; evaluador `ast` propio en
  `validaciones_tramite`, sin `eval`). **El CUIL de la sesión es siempre la
  primera clave de la búsqueda**; la segunda es un campo del formulario por
  orden. Los nombres de los campos los arma el servidor
  (`nombres_de_campos`, `POST /admin/tramite-tipo/nombres`). Una fórmula que
  nombra algo que no existe no se guarda (`error_de_formula`). Un dato que
  falta no vale 0: la validación no pasa.
- **Requisitos para iniciar** (`TipoTramite.requisitos`): funciones sin
  segunda clave, siempre bloqueantes, evaluadas al enviar y **al abrir**
  (`GET /api/tramite/requisitos/{id}`: si no se cumplen, la app muestra los
  mensajes en vez de los campos, y trae los calculados que no dependen de
  otro campo). **Campo extraído o calculado** (`tipo_dato = "calculado"`):
  su ingreso es la función marcada `ingreso`; el servidor lo propone
  (`calculados`), el afiliado puede corregirlo y, si lo hace, vale lo suyo
  con aviso al operador (`corregidos`); puede tener validaciones como
  cualquier campo (una fija infiere el tipo del límite).
- `sistema.tramites_de_este_tipo` / `tramites_abiertos_de_este_tipo` cuentan
  los pedidos del afiliado de ESE formulario: «una sola vez» es un requisito
  (`== 0`), no una brecha. **Desde 2026-10-18, once datos más**
  (`DATOS_SISTEMA`; los calcula `db.contexto_validaciones`, ninguno se
  guarda): `credencial_vigente` (código generado y vigencia no vencida; sin
  fecha, vigente), `numero_credencial`, `edad`, `antiguedad_meses`,
  `ultimo_recibo_periodo`, `meses_sin_recibo`, `ultimo_recibo_bruto`,
  `empleador_cuit`, `empleador_nombre`, `tramites_abiertos` y
  `dias_desde_ultimo_pedido_de_este_tipo`; y desde 2026-10-28 `nombre` y
  `cuil`, para EXTRAER en un campo calculado (el Asistente de trámites los
  pone adelante de todo formulario). Un dato nuevo es una entrada ahí
  más su cálculo en `contexto_validaciones` **y su ayuda en `AYUDA_SISTEMA`**
  (grupo, qué devuelve, ejemplo, qué significa; `AYUDA_FUNCION` para las
  funciones; `COMO_SE_COMPARA` por tipo): sin ayuda el test falla, y cada
  ejemplo tiene que compilar. El constructor la muestra al elegir (línea
  bajo la fila + `title` de la opción) y entera en el modal "Datos y
  funciones" (`overlay-ayuda-funciones`, buscable); el asistente, en su
  catálogo (`Catalogo` de app.js). Las tres pantallas leen
  `catalogo_funcion()`, nada a mano.
- **En vivo** (`POST /api/tramite/validar-campo`, D3): solo las funciones
  marcadas `en_vivo`, respuesta pasa / no pasa con el mensaje y NUNCA la fila;
  **diez intentos por sesión y formulario** (`EN_VIVO_MAX_INTENTOS`, 429
  después, se limpia con el envío que entra) para que la respuesta no sirva
  para enumerar una lista. Cortesía: el servidor decide al enviar.
- **`db.contexto_validaciones(sid, cuil, tipo, valores)`** arma en UNA sesión
  los datos del sistema (`DATOS_SISTEMA`) y trae de antemano las filas de
  lista que el envío necesita: `evaluar_envio` sigue siendo puro. Sin contexto
  (banco de pruebas sin CUIL) las funciones no se evalúan y se cuenta
  `sin_contexto`; el banco las prueba contra un afiliado real del padrón.
- El constructor de empresa no ofrece funciones ni calculados (D7, segunda
  vuelta).

- **No son tipos de dato**: capa componible sobre el campo (0..N por campo),
  cada una con `bloquea` (frena con mensaje) o `avisa` (pasa y queda en
  `Tramite.advertencias` para el operador).
- **Motor en `validaciones_tramite.py`**, puro y sin DB. Una validación mal
  formada NO se guarda (saneo en el alta, como `error_de_expresion`).
- **`evaluar_envio()` es LA única implementación**: la usan el envío real
  (`/api/tramite` y su espejo de empresa), el banco de pruebas del
  constructor (`POST /admin/tramite-tipo/probar`) y su espejo JS en vivo del
  trabajador (cortesía; el servidor decide).
- **Reglas de consistencia referencian campos POR ORDEN, no por id** (editar
  un tipo reemplaza los campos). En el constructor JS guardan referencias de
  objeto y se convierten a índice al serializar.
- **UI**: constructor con estética "Expediente" (lomo numerado, sellos
  BLOQUEA/AVISA, teléfono del afiliado con banco de pruebas editable);
  trabajador con carátula de marca, progreso, validación on-blur y sello
  "ENVIADO" al presentar. Mockup rector en
  `disenos/constructor-tramites-propuestas.html`.
- En la fase `lista`: se guardan **hechos, no derivados** (fecha de
  afiliación, no "antigüedad").

## Consultas sobre el convenio (RAG) — piloto
Módulo `convenio`, **opt-in** (fuera de `MODULOS_INICIALES`). El admin carga
el CCT y sus actas en PDF; el trabajador pregunta en lenguaje natural y
recibe una respuesta citando el artículo. Plan y las decisiones en
[`PLAN_RAG_CONVENIO.md`](PLAN_RAG_CONVENIO.md); la medición que eligió el
modelo, en `medicion_rag/`. Reglas vigentes:

- **Embeddings LOCALES** con `fastembed` + ONNX, sin `torch`.
  `intfloat/multilingual-e5-large`, `vector(1024)`. Elegido midiendo tres
  modelos contra el convenio real: 94% de recall@8 contra 76% y 47%.
- **`fastembed` va PINNEADO EXACTO** en requirements. Cambió el pooling de
  ese mismo modelo entre versiones: si cambia la librería, los vectores
  guardados dejan de ser comparables con las consultas nuevas Y NADA FALLA.
  Por eso `db.MODELO_EMBEDDING` guarda librería + modelo, y se escribe en
  cada fragmento.
- **`passage_embed` / `query_embed`, nunca `embed()`**: e5 es asimétrico y
  usa un prefijo distinto para documento y para pregunta.
- **La indexación NO corre en el request**: tarda ~9 minutos por convenio.
  Va en un hilo, de a lotes de 8, dejando el progreso en el documento. Al
  arrancar, todo lo que haya quedado en `procesando` se marca como error —
  ninguna indexación sobrevive a un reinicio.
- **LA BARANDA DE "NO LO ENCONTRÉ" NO ES UN UMBRAL.** Se midió: una pregunta
  que el convenio no contesta pero del mismo tema puntúa 0,816 y la peor
  legítima 0,826 — no hay umbral que las separe. El umbral (0,79) es solo un
  filtro barato para lo evidente. **El control real es el prompt**, y por eso
  RAG usa `claude-opus-5` y no el `claude-sonnet-4-6` del extractor.
- **Aislamiento en el WHERE**, no en un filtro posterior: `sindicato_id` +
  `convenio_id` + documentos vigentes. Así un fragmento ajeno no puede llegar
  a Claude aunque falle el código de arriba.
- **Al trabajador se le muestran solo las fuentes CITADAS**, no las 8 que se
  le pasaron al modelo.
- Un sindicato puede tener **varios convenios** y **el trabajador elige**.
- `/app/convenio` **no figura en el menú** (decisión de producto del piloto).
  No estar listada NO es control de acceso: exige sesión y módulo igual.

**Test de aceptación**: `medicion_rag/test_aceptacion_bloque3.py`. Hay que
volver a correrlo cada vez que se toque el troceo, el modelo o el prompt.

## Panel Sindical (dashboard del admin de sindicato)
Especificación rectora en [`docs/DASHBOARD.md`](docs/DASHBOARD.md) (+ mockup
`docs/dashboard-sindical.html`); branch `feature/dashboard-sindical`. Módulo
habilitable `"dashboard"` (opt-in, fuera de `MODULOS_INICIALES`). Reglas
vigentes:

- **El alcance de seccional se impone en los filtros, en un solo lugar**
  (2026-10-17, `PLAN_ALCANCE_SECCIONAL.md` bloque 4): `main._filtros_dashboard`
  llama a `dashboard.imponer_alcance(f, alcance)`, que deja `f["seccionales"]`
  = lo pedido ∩ el alcance (o el alcance entero; vacío = `[0]`, sin filas) y
  `f["alcance"]` para lo que distingue impuesto de elegido (el mapa). Los
  detalles del modal "Ver", el buscador de afiliados y el Asistente reciben
  el alcance aparte. Un endpoint nuevo del panel que use `_filtros_dashboard`
  lo hereda; uno que reciba un id de persona tiene que chequearlo.
- **Agregados 100% en SQL** (`dashboard.py`), con índices compuestos que
  empiezan por `sindicato_id` + fecha. Columnas analíticas en
  `ReciboVerificado` (`procesado_en` ordenable, `cuit_empleador`, `bruto`,
  `monto_diferencia`, `formato`, `categoria`, `fecha_ultimo_deposito`) —
  duplican lo que ya está en `detalle` (JSON) porque un JSON no agrega con
  índices; las llena `dashboard.campos_analiticos()` en `/api/validar`.
- **Endpoints** `GET /admin/dashboard/{kpis, serie-recibos, validacion,
  diferencias-empresa, tramites-seccional, notificaciones, formato-semana,
  semaforo, consultas, explorador/{fuente}, filtros}` + los del modal "Ver"
  (`detalle/recibo/{id}`, `detalle/tramite/{id}`, `detalle/notificaciones`,
  `detalle/notificacion/{id}/destinatarios`, `detalle/consulta/{id}`).
  Sesión de admin + módulo; el `sindicato_id` sale SIEMPRE de la cookie,
  jamás de un parámetro.
- **Privacidad (test en `test_dashboard.py`)**: el detalle de recibos
  muestra nombre/CUIL **y empresa** SOLO si `enviado_sindicato=true`; el
  CASE está en el SQL, no en el frontend. En el modal "Ver" de un recibo NO
  enviado, el servidor además BORRA nombre/CUIL/legajo y el empleador del
  JSON guardado antes de responder (`dashboard.anonimizar_detalle`, única
  implementación, la usa también Reportes). Los **agregados** cuentan todo,
  enviado o no; las **filas** de no enviados solo salen si el sindicato
  firmó la cláusula de confidencialidad (ver "Reportes" en Decisiones).
- **Dos estados de validación** (OK / con diferencias): "en revisión" no
  existe a nivel recibo (decisión de Sd 2026-08-29). Tipos de notificación
  = `origen` real (manual/sistema). KPI "Afiliados registrados" =
  `registrado=True` vs. padrón (foto, sin filtro de fecha).
- **Consultas al bot**: se reutiliza `ConsultaConvenio` del piloto RAG
  (+columna `tema`), todo el carril detrás del flag de plataforma
  `dashboard_consultas_bot_habilitado=false` (apagado → 404, invisible).
- **STD/PRO futuro**: el explorador se gatea con `_exigir_dashboard_detalle`
  (main.py), separado a propósito — cuando existan los módulos STD y PRO
  (excluyentes), se cambia solo ese helper.
- **Config**: `Sindicato.color_destacado` (default `#E5188F`, SOLO
  selecciones/filtros activos del dashboard, editable solo por plataforma) +
  umbrales del semáforo por empresa (`semaforo_verde_hasta_dias=35`,
  `semaforo_amarillo_hasta_dias=60`, en `ConfiguracionPlataforma`).
- **Rendimiento**: `medir_dashboard.py` siembra 50.000 recibos sintéticos en
  el Postgres local y cronometra cada endpoint (criterio < 1 s; medido 80 ms
  el peor). El tenant sintético queda en la base local para desarrollo
  (`--limpiar` lo borra).
- **El "hoy" del panel lo dice el SERVIDOR** (`data-hoy` en `<main>`,
  2026-09-13), no `new Date()`: todo el rango cuelga de esa constante y el
  servidor valida contra la hora de Buenos Aires, así que un dispositivo
  adelantado pedía "mañana" y el panel quedaba con todo en "—" tras un 422
  mudo. Es la regla de `fechas.py` del lado del cliente. Y como red, **un
  rechazo del servidor se ve**: el `detail` del 422 se muestra en un cartel
  arriba de los KPIs y en cada panel, en vez de morir en un `catch`.
- **UI**: página propia `GET /admin/dashboard` (`templates/dashboard_v2.html` +
  los módulos Preact de `static/panel_v2/`, desde 2026-10-25), linkeada desde la tira de /admin y la portada,
  gateada por módulo. Chart.js 4.4.9 VENDOREADO en `static/chart.umd.min.js`
  (jamás CDN); `/static/` sale con `Cache-Control: public, max-age=3600` +
  sello `?v=` (mismo patrón que /logo). Estado de filtros serializado en la
  query string (link compartible). Debounce 250 ms + AbortController, error
  por panel con reintento.

## Lotes de datos sintéticos (para que la demo se luzca)
`cargar_lote_sindicato.py --sindicato "NOMBRE"` puebla cualquier sindicato ya
existente: 6 seccionales, ~12 empresas, 100 trabajadores con cuenta (**clave
= los 5 primeros dígitos del CUIL**), 5.000 recibos, 5 tipos de trámite +
2.000 trámites, 200 notificaciones, 30 noticias y 20 beneficios. Reglas:

- **Los recibos NO se inventan**: se arman con el catálogo real del sindicato
  y se AUTOCORRIGEN contra `validador.validar()` (hasta 4 pasadas, ajustando
  cada aporte al "esperado" del motor) → ~80% OK con cualquier catálogo; los
  errores del 20% se inyectan después, sobre un recibo ya correcto.
- **Todo con contenido de verdad**: formularios temáticos respondidos, ida y
  vuelta sindicato↔afiliado en los trámites que avanzaron, notificaciones de
  sistema citando el expediente real. Nada de registros vacíos que solo
  sirvan para el tablero.
- Determinista por sindicato, idempotente (aborta si el lote ya está) y
  `--limpiar` borra exactamente el lote sin tocar la demo original.
- Le habilita al sindicato los módulos que el lote necesita (dashboard,
  trámites, notificaciones, noticias, beneficios).
- Los códigos de tipo de trámite van prefijados con la sigla del sindicato
  (el `numero_expediente` es único en TODA la plataforma y su prefijo sale
  del código del tipo).
- **Perfiles de recibo por convenio**: un sindicato puede registrar en
  `cargar_lote_sindicato.PERFILES` una función que arma sus líneas de ingreso
  según SU convenio, en vez del armado genérico. `cargar_bancaria.py` es el
  ejemplo: reproduce el CCT 18/75 con la **grilla firmada de agosto 2026**
  (básico de la categoría + "Complemento salario conformado" hasta el
  conformado, adicionales en **montos fijos**, ROE por la tabla de tramo de
  bruto × ROE del banco, antigüedad embebida en el básico, cajero función +
  falla de caja como dos líneas). Hasta el 2026-10-13 tomaba el conformado
  como básico y los adicionales como % del inicial, y estaba mal. Los rasgos estables del trabajador (antigüedad, si es cajero,
  título) salen de `trab["semilla"]`, derivada del CUIL — no se sortean en
  cada recibo.

## Robots E2E (Playwright) — ver `e2e/README.md`
Pruebas de punta a punta contra la app real (servidor + Postgres + JS del
frontend), separadas de la suite unitaria porque necesitan el entorno
levantado. Playwright es dependencia de DESARROLLO (`requirements-dev.txt`),
**jamás** en `requirements.txt`. Reglas vigentes:

- Las páginas se piden con la fixture `nuevo_actor("nombre")`, nunca
  `browser.new_context()` a mano: esa fixture es la que aplica video/traza y
  acomoda las ventanas.
- **Con `--headed` en Windows la ventana se abre DETRÁS y `bring_to_front()`
  no alcanza** (el SO no deja robar el primer plano): se fija TOPMOST y en su
  franja de pantalla, ver `e2e/ventanas.py`. Con dos actores, uno por mitad.
- Cada robot narra lo que hace con `informe.paso()` / `informe.dato()`: al
  final sale un resumen por terminal y la ficha `e2e/resultados/informe.html`
  (se abre sola con `--headed`).
- Los prerequisitos de datos van en fixtures idempotentes con `pytest.skip`
  explicando cómo prepararlos, nunca fallando críptico.
- El flujo de lectura por IA (`/api/leer`) NO se robotiza: gastaría créditos
  de Anthropic en cada corrida.

## Noticias (sindicato → trabajador)
Modelo `Noticia` (db.py): título, bajada, texto completo (con auto-link de
URLs), vigencia por fecha_desde/fecha_hasta (ambas obligatorias), hasta 2
imágenes. Admin la carga en `/admin` → Noticias. El trabajador la ve en la
portada (dos, como notas de tapa; la cinta de Noticiero lleva tres) y en la
pestaña Novedades — detalle en HISTORIAL.md. **«On top»** (`Noticia.on_top`,
2026-10-26): la marcada va primera mientras esté vigente, en la portada y en
Novedades; las demás, de la más nueva a la más vieja (`db.noticias_vigentes`).

## Beneficios (sindicato → trabajador)
Modelo `Beneficio` (db.py): rubro, descripción, link opcional, vigencia
(ambas fechas obligatorias), una imagen. Carrusel en la portada del
trabajador (`.carrusel-wrap`/`.carrusel-track` en marca.css) — detalle en
HISTORIAL.md.

## Áreas, permisos y ruteo de trámites (Áreas V2)
Rama `areas-permisos-v2`, **sin desplegar todavía**. Plan completo en
[`SPRINT_AREAS_V2.md`](SPRINT_AREAS_V2.md) (decisiones N1–N11); narrativa en
HISTORIAL.md. Lo esencial:

**Dos ejes que se cruzan.** El **área** dice QUÉ hace un usuario (qué
secciones del panel toca, qué trámites le caen); la **seccional** dice
SOBRE QUIÉNES (qué padrón, qué trámites, a quién puede notificar). Un
usuario y su área tienen que ser de la MISMA seccional — lo fuerzan las
rutas.

**`modulos.py` vs `permisos.py`.** No son lo mismo y es la decisión central:
`modulos.py` dice qué **contrató** el sindicato (lo decide plataforma);
`permisos.py` dice qué puede **tocar** cada usuario dentro de eso (lo decide
el Super Admin). Un módulo abre varias secciones — "recibos" abre seis — por
eso el permiso se guarda por sección, no por módulo. El efectivo es
`((área + agregados) - bloqueados) ∩ secciones_de_modulos`: el bloqueo le
gana al área y también a un agregado individual.

**Gateo fail-closed de las rutas.** `main.PERMISOS_RUTAS` mapea las 73 rutas
`/admin/*` a su sección y se resuelve dentro de `exigir_sindicato()` por
`request.scope["route"].path`. Una ruta que nadie clasificó **se rechaza**:
el olvido se nota, no se filtra. Las únicas exentas están en
`RUTAS_ADMIN_SIN_PERMISO` (login, salir, portada, panel, dashboard).

**Alcance de seccional** (`db.alcance_seccional`): `None` = todas,
`{id}` = esa sola, `set()` = ninguna (defensivo). Una sola regla para los
tres roles, y se aplica **dentro de la consulta**, no filtrando después.

**Ruteo de trámites.** El formulario declara a qué área cae: mapa explícito
por seccional (`DestinoTipoTramite`) y, para las seccionales que nadie
mapeó, un `area_destino_default_id` **obligatorio** — sin él una seccional
nueva dejaría trámites sin dueño y en silencio.

**Pase entre áreas.** Solo si el formulario lo declara (`permite_pase`) y
solo hacia la lista **cerrada** de `PaseTipoTramite`: el circuito se diseña
de antemano y es auditable. El área que derivó conserva LECTURA. Todo pase
va al chat del trabajador nombrando **áreas, nunca personas**.

**Responder y cambiar el estado son un solo acto.** No hay ruta separada de
cambio de estado: `agregar_nota_tramite(..., estado_nuevo=...)` deja UN solo
evento en el chat. Antes, un mismo acto aparecía dos veces.

## Seccionales del sindicato
Modelo `Seccional` (db.py): sindicato_id, nombre, `ve_todas`, **domicilio
estructurado con coordenadas** (ver "Georreferenciación") y contacto
(teléfono, WhatsApp, mail, horario). Alta guiada en `/admin` → Seccionales
(crear y borrar, solo Super Admin; editar y ubicar, también el Admin de
Seccional sobre la suya). `Trabajador.seccional_id` opcional. Noticias y Beneficios pueden dirigirse
por seccional (`destino_seccionales`, lista vacía = todas) — detalle en
HISTORIAL.md.

Desde Áreas V2 dejó de ser un dato descriptivo: la seccional **acota** lo
que un usuario ve (sus trámites, a quién puede notificar, qué padrón toca).
`ve_todas` es la excepción — nace tildada en "Sede Central" y sus usuarios
alcanzan todas las seccionales del sindicato.

## Georreferenciación de Seccionales y domicilios (2026-09-12)
Las Seccionales y el domicilio del afiliado tienen **el mismo bloque de
campos** (`geo.CAMPOS_DOMICILIO`: calle, numero, piso_depto, localidad,
provincia, codigo_postal, direccion_texto, latitud, longitud, precision_geo,
geo_actualizado), la misma carga guiada y la misma función de guardado. Un
test verifica que las dos tablas no se separen. Detalle en HISTORIAL.md.

**Qué se exige de cada uno (2026-09-13, decisión de Sd).** No es lo mismo, y
por eso son dos listas en `geo.py`:
- **Seccional: dirección completa y el globo en la puerta.**
  `OBLIGATORIOS_SECCIONAL` (provincia, localidad, calle, altura) +
  `precision_geo` en `PRECISIONES_SECCIONAL` = `exacta` o `manual`. Son
  pocas, las carga el sindicato y una sola vez, y el afiliado usa ese punto
  para ir: un centroide de localidad lo manda al centro de la ciudad sin
  avisarle. `aproximada` NO alcanza -- la diferencia con `manual` no son los
  metros sino que alguien miró el mapa y responde por el punto. Y `manual` es
  la vía de escape que mantiene en pie la otra regla: si Georef y Nominatim no
  responden, el asistente abre el mapa igual (`geo.CENTRO_ARGENTINA`) y el
  punto se marca tocando, así que **ninguna API de terceros bloquea el alta**.
- **Afiliado: provincia y localidad, nada más** (`OBLIGATORIOS_AFILIADO`). Es
  lo que el sindicato necesita para agrupar y dirigir por zona; exigirle la
  altura y un globo a quien se registra desde el teléfono es perderlo en el
  alta. Lo fino se muestra marcado "(opcional)". Rige en las CUATRO puertas por
  las que entra un domicilio -- alta manual del admin, alta masiva (por línea:
  las incompletas quedan afuera y la pantalla dice cuántas, nunca en silencio),
  registro del afiliado y su perfil --, con `geo.faltan_campos` como única
  implementación. En el registro el domicilio se guarda **como un bloque**:
  reemplaza entero al que hubiera o no toca la fila, nunca se fusiona campo por
  campo (así no aparece una calle de Rafaela con la localidad de La Plata).

- **La geocodificación es SIEMPRE del lado del servidor, con caché.** Nunca
  desde el navegador: así se controla la tasa (Nominatim permite 1 pedido por
  segundo y bloquea por IP al que se pasa), se cachea en `GeoCache` (TTL 90
  días) y el día que una de las dos APIs cambie el formato se arregla en un
  archivo y no en el JS de cuatro pantallas.
- **A Nominatim NO se lo autocompleta tecla a tecla.** Se geocodifica solo
  cuando una persona aprieta "Buscar". Las sugerencias de localidad en vivo
  salen de **Georef**, cuya política lo permite y que existe para eso.
- **Sin claves ni cuentas**: Georef (`apis.datos.gob.ar/georef/api`) y
  Nominatim (OSM) son públicas. Lo único que piden es un User-Agent que
  identifique la app, que es `geo.USER_AGENT`.
- **Ningún fallo de esas APIs bloquea un alta.** Sin respuesta, la fila se
  guarda `sin_geo` con un aviso; el panel la marca como pendiente. Una
  seccional sin ubicar es un estado válido del sistema.
- **Sin coordenadas válidas no hay precisión que valga**: `campos_para_guardar`
  fuerza `sin_geo`. Una fila que dice "exacta" con lat/lon en NULL es peor que
  una que admite no estar ubicada. Las cuatro son `exacta` / `aproximada` /
  `manual` (alguien arrastró el globo) / `sin_geo`.
- **La ubicación del trabajador es EFÍMERA y solo vive en el navegador.** En
  "Seccionales cerca de mí" el permiso se pide al tocar el enlace (nunca al
  abrir la app), la posición se usa para ordenar la lista y se descarta: **no
  viaja al servidor ni se guarda**. La distancia la calcula el cliente
  (haversine en `mapa.js`). Negar el permiso no rompe nada: se mide desde el
  domicilio guardado y, sin domicilio, se ordena por provincia.
- **Leaflet va VENDOREADO** en `static/vendor/leaflet/` (jamás CDN, mismo
  criterio que Chart.js) con el sello `?v=` obligatorio de `/static/`. Las
  **teselas de OSM no se cachean** (su política) y **el service worker sigue
  sin cachear nada**: sin conexión se muestra la dirección en texto.
- El mapa del Panel Sindical (`GET /admin/dashboard/seccionales-geo`) devuelve
  **solo agregados** — seis indicadores por seccional— y **ignora el filtro de
  seccional**, porque el mapa ES el selector. Escala de color fija de la app,
  no la marca del sindicato.
- **Los dos mapas de tablero dibujan la MISMA burbuja** (`MapaMT.burbuja`,
  2026-09-13): el TAMAÑO es una cantidad, el BORDE el color de la escala, el
  RELLENO dice si está seleccionada (el destacado del panel, fucsia por
  default) y adentro va el logo del sindicato en marca de agua. Son `divIcon`
  de Leaflet y no `circleMarker` — un círculo de SVG no lleva una imagen
  adentro sin un `<pattern>` por marcador. La forma, la escala
  (`MapaMT.ESCALA`) y el diámetro (raíz cuadrada: el ojo compara áreas) viven
  en `mapa.js`, y el cromo (`.mapa-panel`, `.mapa-leyenda`, `.mapa-pop`,
  `.mt-burbuja`) en `marca.css`: un mapa nuevo los usa, no los copia.
- El alta masiva de trabajadores **no geocodifica**: cien direcciones a un
  pedido por segundo son cien segundos colgado. Las ubica después el botón
  "Georreferenciar pendientes", en segundo plano, con el avance en la tabla
  `GeoPadron` (en la base y no en memoria: Render corre un worker por núcleo).

## Áreas y Usuarios del sindicato (self-service)
`/admin` → pestaña "Áreas y Usuarios" (antes "Administradores"), con dos
sub-pestañas: **Áreas** (alta, perfil de permisos y activación) y
**Usuarios** (alta/edición/activación de `UsuarioSindicato`, con su rol,
seccional y área). Scopeada siempre al `sindicato_id`, y para un Admin de
Seccional además a SU seccional. Solo la ven los dos roles de administrador
— es la única sección que NO se puede asignar a un área
(`permisos.SECCION_SUPER_ADMIN`, a propósito fuera de `SECCIONES`).
La clave inicial es transitoria y el Super Admin puede **restablecer** la de
un usuario de su sindicato desde la fila («Restablecer clave») — ver "Alta
de administradores y clave inicial". No se puede desactivar al último administrador activo —
detalle en HISTORIAL.md.

## Alerta de posible adulteración en recibos
`extractor.extraer()` evalúa señales de edición en totales/CUIL/CUIT/fechas
(alta certeza únicamente). No bloquea al trabajador; guarda el archivo en
`ReciboSospechoso`, visible solo por el admin de **plataforma** en "Recibos
con alerta" — detalle en HISTORIAL.md.

## Versionado
`version.py`: `VERSION_TRABAJADOR`/`VERSION_ADMIN`/`VERSION_PLATAFORMA` +
`FECHA_VERSION`. **La versión se sube sola en el mismo commit** (regla 3 de
`FLUJO.md`, reescrita 2026-09-05): solo arreglos → +1 al patch; funcionalidad
nueva → +1 al minor y el patch vuelve a `01` (ej. 0.28.02 → 0.29.01). Sube
SOLO la app que se tocó (Trabajador, Admin o Plataforma); las otras quedan.
Sd decide solo cuando hay duda de si algo cuenta como funcionalidad nueva.
Antes de escribir el número, `git fetch` y mirar `origin/main:version.py`:
otra rama puede haber movido otra app.
**`FECHA_VERSION`, la hora es real, no inventada**: Claude no tiene reloj
propio — para no repetir el bug de poner "12:00" fijo a mano (encontrado
2026-08-24), correr `date "+%Y-%m-%d %H:%M"` (Bash) y usar ese valor real.

## Datos de la IA y fórmulas: nada se evalúa crudo
Todo importe que llega de `extractor.py` pasa por `validador.a_numero()`
antes de entrar a una cuenta (la salida de un modelo NO es un contrato: un
`null` o un texto reventaban la suma y el trabajador veía el 500 genérico).
Una línea sin importe legible queda AFUERA de los cálculos, con alerta
`importe_ilegible`; nunca vale $0. Una fórmula que no evalúa saltea SU
chequeo con alerta `formula_invalida`, no tumba el recibo. Y `/admin/formula`
prueba la expresión con `validador.error_de_expresion()` antes de guardarla:
una fórmula rota no se guarda, porque si no falla meses después en la
pantalla del trabajador y no en la del admin que la escribió. El mensaje del
handler global (`error_no_manejado`) es genérico a propósito: cubre TODA la
app, no solo recibos. El catálogo del sindicato tampoco se toma como
confiable: códigos y alias se normalizan (`_clave`, `_alias_de`) antes de
matchear. Detalle en HISTORIAL.md, "el 500 genérico que mentía".

**Haber o descuento lo dice dónde está impresa la línea, nunca el signo**
(2026-10-11). El extractor devuelve `lineas[].seccion` (`haberes` /
`no_remunerativos` / `descuentos`) y `validador.repartir_por_zona` es la única
implementación: una línea entre los descuentos con el signo contrario al de
los descuentos de ESE recibo es un **reintegro** (devolución de Ganancias, de
aportes): no suma al bruto ni a la base de los aportes, entra al neto, y el
total de descuentos impreso puede venir bruto o neto de reintegros. Un haber
negativo sigue siendo haber. Para un concepto pendiente de revisión manda la
sección de la línea, no su tipo. Para uno ya revisado manda el catálogo,
salvo que con la sección leída cierren todos los totales impresos y con el
catálogo no: ahí se toma el recibo y sale la alerta `concepto_mal_clasificado`.
**No hay un tercer rubro "reintegro" en el catálogo** (decisión de SDN): ser
reintegro es del mes, no del concepto (Ganancias retiene un mes y devuelve
otro), y un reintegro de gastos o guardería es otra cosa: un haber no
remunerativo. La pestaña Conceptos dice en qué sección leyó la IA cada código
(`db.secciones_vistas`, últimos 500 recibos) y ofrece "Confirmar como …" /
"Pasar a …". Detalle en HISTORIAL.md, "Reintegros entre los descuentos" y
"Catálogo contra recibo".

## Códigos de error propios (`errores.py`)
Todo error que ve una persona lleva un código (`raise ErrorApp("E-...")`),
que viaja al frontend y se muestra debajo del mensaje. **Solo los errores
reales de lectura pueden decir "probá con otra foto"** (E-RECIBO-01/02,
E-APORTE-01/02) — hay un test que lo verifica sobre todo el catálogo.
`E-INTERNO-00` es el único que admite no saber qué pasó, y por eso lleva un
`ref` de 8 caracteres que se imprime junto al traceback en el log: con eso se
encuentra el error exacto en Render. Un error nuevo se agrega a `MENSAJES`, y
si una ruta puntual merece su propio código ante lo inesperado, va en
`CODIGO_POR_RUTA`.

## Seed histórico de AEFIP: ya no se siembra solo
`db.init_db()` NO llama más a `cargar_seed_si_vacio()` (arreglado 2026-09-03
en la Etapa 0 de entornos): una base creada desde cero queda vacía hasta
`cargar_demo.py` o un alta desde /plataforma. Antes aparecía un sindicato
"AEFIP" fantasma con id=1, justo el caso de la base nueva de Pruebas. La
función sigue existiendo solo a pedido explícito.

## Bitácora y cierre de bloque (regla desde 2026-09-17)

`BITACORA.md` es el índice cronológico del proyecto: una línea por bloque
de trabajo, con qué herramienta se hizo y dónde está el detalle. La
narrativa técnica sigue en `HISTORIAL.md`; el estado vigente, en "Estado
actual" de este archivo. La bitácora **apunta** a ambos, no los repite.

**Al cerrar cada bloque de trabajo, sin que se pida:**

1. Agregar **una línea al final** de `BITACORA.md` (nunca reordenar ni
   editar líneas anteriores), con el formato de la tabla:
   `| AAAA-MM-DD | Code | <Módulo> | <Qué se hizo, una frase> | <commits hash..hash; archivos; sección de HISTORIAL.md> | <Quién> |`
   "Quién" es el código de la persona con la que se trabaja (SDN, ARS,
   AKG…), no "Claude". Si la sesión cubrió varios bloques sin relación,
   una línea por bloque. Si el mes no tiene encabezado todavía, abrirlo
   (`## AAAA-MM — <título corto>`) con la cabecera de la tabla.
2. Si cambió lo que el proyecto **es** o **tiene**, actualizar "Estado
   actual" (y "Pendientes" si se cerró o abrió uno). Si hubo una decisión
   nueva, "Decisiones tomadas". El detalle largo, a `HISTORIAL.md`.
3. Correr `python generar_bitacora.py`: regenera `recursos/bitacora.html`
   desde `BITACORA.md`. Va en el mismo commit que la línea.
4. Si Sd pegó un "cierre de bloque" de Chat o Cowork (formato de
   `docs/chat/PLANTILLA_CIERRE.md`): crear el archivo en `docs/chat/`,
   agregar su línea a la bitácora con herramienta `Chat` o `Cowork`, y
   aplicar lo indicado para `CLAUDE.md`. Si pide publicarlo, generar el
   HTML en `recursos/` y registrarlo en `recursos.SEMILLA`.

**Commits.** El autor del commit es la persona (su `git config user.name`
y `user.email`), nunca "Claude". **Excepción: en las sesiones de Code en la nube
el autor sale como «Claude»** (así viene configurado git ahí; decisión de SDN,
2026-11-14: se deja como está y no se reescribe), siempre con la línea
`Co-authored-by` de abajo. Todo commit cuyo código escribió Claude
Code lleva al pie del mensaje:

```
Co-authored-by: Claude <noreply@anthropic.com>
```

Mensaje en castellano, una línea que diga qué cambia y para quién (como
los que ya hay en el historial). La versión sube en el mismo commit (regla
3 de `FLUJO.md`). Si el `git config` no tiene nombre configurado, avisar
antes de commitear en vez de commitear con un autor genérico.

**Ramas.** Una rama por bloque desde `main` (`feature/…`, `fix/…`,
`sprint/…`). Sobre `demo` no se programa nunca. Las ramas viejas no se
borran por ahora (decisión 2026-09-17, ver `docs/OPERATIVA.md` §8).

**Documentos que llegan de Chat o Cowork** van a `docs/chat/AAAA-MM-DD-tema.md`;
los planes para Code, además, en la raíz como `PLAN_*.md` o `SPRINT_*.md`
(y no se editan una vez acordados). El mapa de dónde está cada cosa es
`docs/INDICE.md`: si aparece una fuente nueva (chat, artefacto, documento),
se agrega ahí.

## Método de trabajo
- Cerrar cada bloque según "Bitácora y cierre de bloque" (arriba). No se pide: se hace.
- Por bloques chicos, verificando la lógica de verdad (rutas y funciones), no
  simulada. Preferir cambios quirúrgicos y probar antes de avanzar.
- Sd tiene skills intermedias de Python, trabaja en Argentina, deploya con
  GitHub + Render (push dispara redeploy).
- **Code mergea sus propios PR sin preguntar** (autorización permanente de
  SDN, 2026-10-11): con el CI en verde y sin conflictos, el PR se mergea a
  `main` (o se le activa el auto-merge) y se avisa en el reporte. Preguntar
  antes cada vez demoraba todo una vuelta de conversación.
- **La suite completa la corre el CI, no la sesión** (2026-10-11): en local
  se corren los `test_*.py` del área tocada; las 4 tandas del CI corren los
  127 archivos en ~4 minutos, contra 20 a 25 en un contenedor de la nube.
- **Code planifica y coordina; los desarrollos, el QA y el deploy se delegan a
  agentes** (Sonnet 5.5), varios en paralelo (regla de SDN, 2026-11-05). Los
  reportes son cortos, con ejemplos, y **cada error se clasifica por origen: la
  app, los recibos de prueba o la configuración** antes de tocar código (en la
  tanda de La Bancaria casi todos los «fallos» eran de configuración).
- **Las preguntas, de a UNA, con opciones y la recomendación** (regla de SDN,
  2026-11-14, vale para todos los proyectos): al refinar una idea o un plan no
  se manda una lista de preguntas. Se hace una sola por vez, con sus opciones
  cerradas (más «otra»), marcando cuál se recomienda y por qué en una línea;
  recién con la respuesta se pasa a la siguiente. Cada respuesta queda como
  decisión numerada en el plan del bloque.
- **Reportes, no narración** (regla de SDN, 2026-10-11): no contar paso por
  paso lo que se va haciendo. Mientras dura el trabajo, un reporte cada ~10
  minutos o al terminar, con tres partes: qué se hizo, qué quedó listo y qué
  queda pendiente. Entre reporte y reporte, nada.
- Sesiones largas acumulan contexto y eso enlentece cada respuesta — para
  bloques de trabajo sin relación entre sí, preferir abrir una sesión nueva
  en vez de seguir apilando todo en la misma conversación.

## Comandos útiles
- **Sesiones de Code en la nube**: `.claude/hooks/session-start.sh` (registrado
  en `.claude/settings.json`) levanta Postgres 16 con pgvector, arma `.venv`
  con Python 3.12 + requirements + pytest/bandit y carga las variables del CI.
  Idempotente (0,2 s si ya está todo); solo corre con `CLAUDE_CODE_REMOTE=true`.
  Con eso `python -m pytest test_x.py` anda desde el primer minuto.
- **Análisis estático** (job `auditoria` del CI): **frenan el PR** `ruff
  check .` (solo errores que revientan al correr, reglas en `ruff.toml`) y
  `bandit -r . -x ./.venv,./e2e,./carga -lll` (seguridad, severidad alta, XSK
  ENT-04). Los de severidad media (`-ll`) solo se informan y van a una
  revisión grupal de código registrada en XSK (`avance.md`, `alcance.md`).
- Correr local (Postgres vía Docker): `docker compose up -d`,
  después `alembic upgrade head`, después `uvicorn main:app --reload`.
- Autodiagnóstico: `python chequeo.py`
- Cargar demo: `python cargar_demo.py` (¡correr alembic upgrade head antes si es Postgres!)
- Migraciones: `alembic upgrade head` (aplicar) / `alembic revision --autogenerate -m "msg"` (crear)
- Promover a la demo: `python promover_demo.py` (o `--solo-pr`). Nunca
  pushear a `demo` a mano.
- Regularizar CUIL/CUIT de una base: `python regularizar_cuit.py diagnostico`
  → revisar la planilla → `aplicar --planilla X.csv` (ensayo) → `--si --quien SDN`.
  Detalle en `DESPLIEGUE_RENDER.md`.
- En la Shell de Render, si `alembic` no se encuentra: usar `python -m alembic upgrade head`
- Reset completo de la base local Postgres: `docker compose down -v && docker compose up -d`
  (espera a que el healthcheck pase) `&& alembic upgrade head && python cargar_demo.py`
- E2E con Playwright (`e2e/`, navegador real): necesita Docker + uvicorn
  corriendo y el lote UOM cargado. Instalar una vez con
  `pip install -r requirements-dev.txt && playwright install chromium`;
  correr con `.venv/Scripts/python.exe -m pytest e2e/ -q`. Playwright es
  dependencia de DESARROLLO: jamás sumarlo a requirements.txt (Render lo
  instalaría al cuete en cada deploy).
- Tests: correr CADA `test_*.py` por separado (loop por archivo), nunca
  `pytest -q` batcheado — módulos comparten estado de import y se
  contaminan entre archivos si corren en el mismo proceso pytest.
- **Los tests SIEMPRE con pytest**: `python -m pytest test_x.py`, nunca
  `python test_x.py`. Corriendo el archivo directo, el módulo se importa
  como `__main__` ANTES de que pytest cargue `conftest.py`, así que el
  engine queda apuntando a la base del `.env` — la de desarrollo, con datos
  de verdad — y el test la llenaría de basura. `conftest.py` detecta ese
  caso y corta con un mensaje, pero la regla es más simple: pytest siempre.
- Si pytest muere de mala manera quedan bases `mitrabajo_test_*` sueltas:
  `python chequeo.py --limpiar-bases-de-test` las borra.
