# HISTORIAL.md — Mi Trabajo

Detalle técnico completo de cada feature: por qué se hizo así, bugs
encontrados y su causa real, decisiones de UI. **Este archivo NO se carga
automático al iniciar una sesión** (a diferencia de `CLAUDE.md`) — abrilo
puntualmente cuando el trabajo toca una de estas secciones y hace falta el
detalle. `CLAUDE.md` tiene el resumen orientador ("Estado actual") con el
mapa de qué existe; acá está el cómo y el por qué de cada punto de ese mapa,
en el mismo orden cronológico en que se construyó.

## Las imágenes se abren solo en los formatos que la app ofrece (2026-12-01, Trabajador 0.64.02, Admin 0.81.04, Plataforma 0.90.03)
- La app ofrece JPG, PNG, WEBP y GIF, pero Pillow abre decenas de formatos más. Ahora hay UNA lista (`imagenes.FORMATOS_PERMITIDOS`; `FORMATOS_FOTO` sin GIF para las fotos de portada y la lectura de documentos) y UNA función (`imagenes.abrir_imagen`) por la que pasa toda apertura de bytes subidos: `imagenes`, `fotos_tema`, `logos`, `lectores`, `preparacion` y la firma de `afiliacion` (solo PNG).
- Un JPEG se acepta solo si es baseline, extendido o progresivo (`imagenes.jpeg_admitido`, recorre los marcadores hasta el primer SOF, antes de decodificar). Un MPO se abre como JPEG. TIFF, BMP, ICO, EPS y los demás dan el mismo error que un archivo que no es imagen.
- `test_formatos_imagen.py` recorre el código con `ast` y falla nombrando cualquier `Image.open` sin `formats=`.
- `pypdf` 6.16.1 a 6.21.4: el texto que `rag.extraer_texto` saca del CCT 18/75 es idéntico byte a byte. En el CI, `pip-audit` queda con versión fija (2.10.1) y sigue informativo.

## Una persona, una identidad de Google: el panel reconoce al afiliado (2026-11-06, Admin 0.80.02, Trabajador 0.59.05)

**El caso de SDN en AEFIP.** Entraba con Google como trabajador (su mail está en su
perfil de afiliado) y como administrador de AEFIP el panel le decía que no tenía
mail: `CuentaPanel.mail` estaba vacío y el panel no miraba su cuenta de afiliado.
Pero la persona es una (el CUIL) y sus datos viven en un solo lugar.

**Qué se hizo.** `db._cuentas_panel_con_mail` suma, además de `CuentaPanel.mail` y
`mail_padron`, la cuenta de AFILIADO del mismo CUIL cuando (a) su `google_sub` es
el `sub` que llega (la misma persona ya entró con Google como afiliada) o (b) su
`mail_declarado` coincide y está confirmado. Al entrar al panel por ahí se guardan
`google_sub` (y el mail, si estaba vacío) en `CuentaPanel`; simétricamente, cuando
la afiliada entra con Google (`entrar_con_google`) se ata también su `CuentaPanel`
sin `google_sub`. «Tu cuenta» muestra «Tu mail (de tu perfil de afiliado)» en vez de
pedir que se cargue de nuevo (`db.mail_sso_de`), y el aviso de «sin cuenta» del
panel sugiere usar la misma cuenta de Google.

**Desvío del pedido, por seguridad: la cuenta de afiliado tiene que PROBAR la
identidad.** Tal cual se pidió ((a) y (b) a secas) había un camino de escalada: el
CUIL de un operador es público y, con el canal de mail apagado, cualquiera se
registra como afiliado con ese CUIL; el ingreso con Google del afiliado acepta el
mail de contacto que esa persona tipeó, lo deja «declarado y confirmado» y guarda
su `sub`; con (a)/(b) o con el atado simétrico, ese `sub` abría el panel del
operador. «Confirmado» solo prueba que la persona controla un buzón, no que sea la
del CUIL. Por eso (a), (b) y el atado simétrico exigen además que la cuenta de
afiliado esté respaldada: `nivel_origen` en `db.SSO_ORIGENES_VALIDOS` =
`mail_padron` (el mail lo cargó el sindicato), `recibo_propio` (un recibo del CUIL
leído por la IA en `/api/leer`) o `presencial` (lo confirmó el sindicato). El mail
de contacto y el declarado sin respaldo siguen sin valer. Consecuencia: una
operadora cuyo afiliado es de nivel 1, o solo con un mail tipeado, tiene que
cargar su mail en «Tu cuenta» del panel (con la clave) o subir un recibo propio.
Aflojarlo es agrandar esa tupla: es una decisión de SDN.

## Google también para el panel del sindicato (2026-11-06, Admin 0.80.01, Plataforma 0.65.13)

Pedido de SDN: que el ingreso a `/admin` también sea con Google «si las condiciones
se cumplen». Ni `CuentaPanel` ni `UsuarioSindicato` tenían mail, así que la cuenta
del operador ganó uno propio.

- **Modelo**: `CuentaPanel.mail` y `CuentaPanel.google_sub` (texto, NOT NULL, default
  `''`, con índice), migración `c6e8a0b2d4f7`. El mail es de la PERSONA, como la
  clave: una cuenta por CUIL.
- **De dónde sale el mail**: (a) el alta de usuario del panel (`POST /admin/usuario`,
  también la edición) y la del primer admin de plataforma (`POST /plataforma/usuario`)
  tienen «Mail (opcional)»; se guarda en la cuenta SOLO si estaba vacía
  (`db.guardar_mail_panel(..., solo_si_vacio=True)`), igual que la clave en
  `_mover_clave_a_la_cuenta`; un mail inválido corta el alta antes de escribir. (b)
  «Tu cuenta» → «Tu mail» (`POST /admin/cuenta/mail`): la persona lo carga, cambia
  o borra, pidiendo la clave actual (una sesión robada no alcanza para atarle un
  Google ajeno); al cambiarlo se suelta el `google_sub`. (c) el `mail_padron`
  (cargado por el sindicato) de su `CuentaTrabajador`, si está empadronada en
  alguno de los sindicatos donde ella es operadora.
- **Qué NO cuenta (desvío del pedido)**: el mail de CONTACTO y el declarado de la
  ficha de afiliado. El CUIL es público y los escribe quien se registre primero
  como afiliado con ese CUIL (con el canal de mail apagado el registro nace abierto):
  habría bastado registrarse como afiliado de un operador, poner un Gmail propio y
  entrar con Google a SU panel. El `mail_padron` lo escribe el sindicato (y un
  sindicato solo toca el de las cuentas por las que responde, `padron_responde_por`).
- **Identificar** (`db.cuenta_para_google("panel", ...)`, `_cuentas_panel_con_mail`):
  primero por `google_sub`, después por mail; cuentas con clave y con algún usuario
  activo en un sindicato activo; el mail tiene que ser de UNA sola cuenta contando
  los dos orígenes (si no, «varias»); una cuenta atada a otro `sub` no se reasigna;
  `debe_cambiar_clave` (clave transitoria) frena a Google (`google_temporal`).
- **Rutas**: `GET /admin/google` (en `RUTAS_ADMIN_SIN_PERMISO`, como `/admin/login`,
  no en `PERMISOS_RUTAS`) y la vuelta por la MISMA `/ingresar/google/callback`
  con rol `panel` en el `state`: las URIs de Google Cloud no cambian. Al identificar
  hace lo que `POST /admin/login` después de la clave (`_seguir_al_panel`: un
  sindicato, sesión directa y `registrar_acceso("admin")`; varios, `/admin/elegir`).
  Si la cuenta no tenía mail, queda el que verificó Google.
- **Restablecer la clave** (Super Admin de un sindicato, o plataforma): al ser
  siempre `fijar_clave_panel(..., debe_cambiar=True)`, esa función borra el
  `google_sub`; el mail de la cuenta se deja (lo cargó un administrador o la
  persona) y la clave transitoria ya frena a Google hasta que elija una propia.
- **Pantallas**: botón en `admin_login.html` (global de Jinja `google_configurado`,
  porque el login del panel se renderiza desde varias rutas), avisos propios del
  panel, campo de mail en las dos altas y bloque «Tu mail» en la portada.
- **Riesgo residual**: el `mail_padron` es compartido entre sindicatos (una fila por
  persona): un sindicato donde la persona también es afiliada y por el que responde
  podría cambiarlo y entrar al panel de otro. Es el mismo supuesto con que ya se
  recupera la clave del afiliado por mail.

## Google acepta cualquier mail de la ficha (2026-11-06, Trabajador 0.59.04, Admin 0.79.02)

**Qué pasó en Pruebas.** SDN probó «Continuar con Google»: Google lo autenticó bien
y la app contestó «No encontramos una cuenta con ese mail confirmado», aunque su
perfil tenía ese mail. Causa: la primera versión (abajo) exigía
`mail_declarado_confirmado`, que solo escribe el registro o la confirmación por
código, y en Pruebas y en Demo el canal de mail está apagado (sin `RESEND_API_KEY`
ni `MAIL_REMITENTE`): nadie podía tenerlo. El mail que se ve en «Tu perfil» es el de
contacto (`mail`) o el del padrón (`mail_padron`), que no contaban.

**Decisión del coordinador.** Google mismo es la confirmación (`email_verified`).
Ahora `db.cuenta_para_google` acepta el mail contra los tres de la ficha
(`mail_declarado`, `mail_padron`, `mail`; en la empresa, `CuentaEmpleador.
mail_declarado` más `Empleador.mail_padron`/`mail` de sus altas, unidas por CUIT),
siempre que sea de UNA sola cuenta REGISTRADA (con clave) entre todas las del rol;
una fila del padrón sin clave no es una cuenta ni cuenta para la unicidad. Sigue
sin reasignarse una cuenta atada a otro `sub` y sigue la regla de la clave
temporal. Al entrar, `db.entrar_con_google` guarda el `sub` y deja el mail como
`mail_declarado` + `mail_declarado_confirmado` (si el declarado estaba vacío o era
ese mail; uno confirmado distinto no se pisa) y sube el nivel a 2: por
`mail_padron` si Google probó el mail del sindicato, por `mail_declarado` solo si
la política de los sindicatos de la persona acepta mails declarados (como el
registro). Textos: «No encontramos una cuenta con ese mail. Ingresá con tu CUIL y
clave y cargá tu mail en Tu perfil».

**Restablecer la clave.** Como ahora vale el mail de contacto, restablecer desde el
panel borra además `mail_declarado` y, en el afiliado, `mail` (junto con
`google_sub` y la confirmación): si no, quien llegó primero seguiría entrando por
Google con su mail. Queda el `mail_padron` (del sindicato) y, en la empresa, el
`Empleador.mail` de cada alta (es de cada sindicato; el panel de uno no toca el
de otro).

**Riesgo residual aceptado.** Una persona que cargue en SU cuenta el mail de otra
(como mail de contacto o declarado) puede hacer que esa otra, si entra con Google
sin tener ninguna cuenta con ese mail, caiga en la cuenta ajena. Lo mitigan la
unicidad entre cuentas (si la otra tiene su cuenta con ese mail, es «varias» y no
entra nadie) y que el encabezado muestra nombre y CUIL.

## Ingreso con Google (2026-11-06, Trabajador 0.59.01, Admin 0.77.08)

> Reemplazado el 2026-11-06 por la sección de arriba: la versión inicial exigía
> el mail declarado confirmado por código.

Pedido de SDN: «incluir la posibilidad de ingresar autenticados con Google a
aquellos que ya estén dados de alta en la plataforma y tengan los datos
necesarios». Regla vigente (reemplaza el «NO se usa auth de terceros»): **auth
propia; Google solo como identidad alternativa para cuentas YA registradas con
mail confirmado, nunca crea cuentas ni reemplaza la clave.**

- **Módulo** `google_auth.py`, sin dependencias nuevas (urllib, como `correo.py`):
  `configurado()`, `url_autorizacion`, `canjear_codigo`, `mail_verificado`. Nada
  lanza; ante cualquier duda devuelve `None` y el ingreso no se abre.
- **Verificación del id_token**: firma RS256 contra las claves públicas de Google
  (`/oauth2/v3/certs`, caché de 1 h, un solo reintento por minuto ante un `kid`
  desconocido) hecha con enteros de Python (RSASSA-PKCS1-v1_5, RFC 8017), más
  `alg` exactamente RS256, `iss`, `aud` = client id, `exp`, `email_verified`,
  `sub`/`email` y `nonce`. Se prefirió a `tokeninfo` (Google lo desaconseja en
  producción y suma un viaje por ingreso). El token además viene del endpoint de
  tokens por TLS con el secreto del cliente.
- **Rutas**: `GET /ingresar/google` y `GET /ingresar-empresa/google` mandan a
  Google con un `state` firmado (`auth.firmar_paso`, 10 min, propósito `google`)
  que lleva el rol y un nonce; el mismo nonce va en una cookie del navegador
  (`google_estado`) y a Google, para que un enlace de retorno armado por un
  tercero (login CSRF) no abra sesión en otro navegador. Una sola vuelta,
  `GET /ingresar/google/callback`, para los dos roles (una URI que registrar por
  entorno). La `redirect_uri` sale de `entorno.URLS` (no del Host: detrás del
  proxy de Render el esquema llega como http).
- **Qué cuenta**: `db.cuenta_para_google` busca primero por `google_sub` y después
  por `mail_declarado` (minúsculas, sin espacios) con `mail_declarado_confirmado`
  no vacío; una y solo una. No sirven `mail` (contacto) ni `mail_padron`. Un mail
  cuya cuenta ya tiene OTRO `sub` no se reasigna. Una cuenta con clave temporal no
  entra por Google. Abre la sesión con `_abrir_sesion_trabajador` /
  `_abrir_sesion_empleador` (cookie del rol, `registrar_acceso`, selector si hay
  pluriempleo): exactamente la del login con clave.
- **Migración** `a5c7e9b1d3f6`: `google_sub` (texto, NOT NULL, default `''`, con
  índice) en `cuentatrabajador` y `cuentaempleador`, como el resto de las columnas
  de texto del proyecto.
- **Restablecer la clave desde el panel** (Admin) ahora también borra `google_sub`
  y `mail_declarado_confirmado`: restablecer es «le devuelvo la cuenta a su dueño
  porque alguien llegó primero», y el mail confirmado del que llegó primero le
  habría seguido abriendo la cuenta por Google. El mail queda guardado; la
  persona lo reconfirma en Tu perfil. Efecto lateral buscado: el mail del
  impostor deja de servir también para los códigos de recuperación.
- **Fuera de alcance**: el panel del sindicato (`CuentaPanel`/`UsuarioSindicato`
  no tienen mail confirmado; habría que agregar el campo y su flujo de
  confirmación) y plataforma.
- **Pantalla**: botón «Continuar con Google» (enlace, SVG en línea, sin cargar
  nada de Google) debajo del formulario de ingreso, solo si hay claves
  (`templates/_google_boton.html`); los ingresos son standalone, fuera de los dos
  modelos de diseño. Tests: `test_google_login.py` (sin red).

## Auth — detalle de los dos fixes de sesión (2026-08-16)

**Cookie de sesión separada por rol**: los tres roles (`sindicato`,
`plataforma`, `trabajador`) usaban una única cookie (`sesion_mitrabajo`)
para los tres. Una cookie es del navegador entero, no de una pestaña:
loguearse con un rol en una pestaña pisaba en silencio la cookie que otra
pestaña, con otro rol, necesitaba -- reportado como "vuelvo a la pestaña de
admin después de un rato y me dice que tengo que loguearme, aunque activo".
**Esta era la causa real** del síntoma que se había atribuido (sin
confirmar) a un corte de conexión de Postgres en Render, ver más abajo.
Fix: `COOKIES_POR_ROL` (main.py) mapea cada rol a su propia cookie
(`sesion_sindicato`/`sesion_plataforma`/`sesion_trabajador`, más
`sesion_empleador` sumada después con el 4to actor); `sesion_actual(request,
rol)` pide el rol explícito y lee solo esa cookie (ya no hay una sesión
"genérica" del navegador); `exigir_sindicato`/`exigir_plataforma` son los
helpers que las rutas usan para exigir sesión de un rol puntual. El
middleware de renovación recorre las cookies y renueva cada una que esté
presente y vigente, así una request de cualquier pestaña mantiene vivas
TODAS las sesiones de rol que el navegador tenga activas a la vez, no solo
la de esa pestaña. Efecto colateral esperado, una sola vez al deployar:
quien tuviera una sesión activa con la cookie vieja quedó desloguead@ (hay
que volver a entrar).

**JSON crudo en pantalla al fallar un POST de página completa** (2 rondas):
los `<form>` de `/admin` y `/plataforma` son POST de página completa, no
fetch. Si la ruta respondía con una excepción -- sesión vencida
(`HTTPException` 403/401) o cualquier otra sin manejar (ej. un 500 por un
hipo transitorio) -- el navegador reemplazaba TODA la pantalla por el JSON
crudo de FastAPI ("error técnico feo en pantalla negra"). Dos manejadores
nuevos en main.py, usando el mismo criterio (`_es_navegacion_de_pagina`:
pide `text/html`, no es una llamada fetch/JS que ya sabe leer el JSON con
`await r.json()`; y `_panel_de(path)`/`_rol_de(path)`, a qué pantalla y rol
corresponden según el prefijo de la ruta):
- `sesion_vencida_o_denegada` (`@app.exception_handler(HTTPException)`):
  con sesión inválida/inexistente del rol que esa pantalla necesita Y
  navegación real, redirige a `/admin` o `/plataforma` (login) en vez del
  JSON. Un 403 legítimo con sesión VÁLIDA del rol correcto (módulo no
  habilitado, CUIL ajeno, etc.) no se toca.
- `error_no_manejado` (`@app.exception_handler(Exception)`, ya existía para
  garantizar JSON siempre): con navegación real, además redirige al panel
  (`/admin?error=guardado` o `/plataforma?error=guardado`, con un aviso "No
  se pudo guardar, probá de nuevo") en vez del JSON crudo.
- **Ojo**: originalmente se sospechaba que el 500 intermitente reportado
  ("se corta a los 2-3 minutos, específicamente al guardar") era Postgres
  en Render cortando conexiones ociosas -- el engine (db.py) usa
  `pool_pre_ping=True` + `pool_recycle=300` + keepalives de TCP por las
  dudas, mitigación que se mantiene por las dudas pero **no era la causa
  real**: un repro concreto del usuario (dos pestañas, roles distintos)
  apuntó a la cookie compartida de arriba. Si vuelve a aparecer un 500 sin
  relación a pestañas/roles, revisar los logs de Render (traceback completo
  con `traceback.print_exc()` en `error_no_manejado`).

## Decisiones tomadas — detalle de implementación

**Tamaño de logos, unificado en 76px (2026-08-14)**: el logo de plataforma
en los 4 logins (`admin_login.html`, `plataforma_login.html`,
`trabajador_login.html`, `elegir_sindicato.html`, clase `.logo-recuadro`) y
el logo del sindicato en el resto de las pantallas (`portada.html` vía
`.enc .logo`/`.enc .logo-fallback` en marca.css, `verificar_credencial.html`)
comparten el mismo tamaño de 76px. En trabajador.html y admin.html, donde el
logo de plataforma y el del sindicato conviven en el mismo header
(`.logo-plataforma-header` + `.sind`), se agrandaron los DOS juntos para que
no queden desparejos entre sí.

**Sin fondo blanco forzado + reducción en mobile (2026-08-15)**: todas las
clases de logo de plataforma/sindicato (`.logo-recuadro`, `.enc .logo`,
`.logo-plataforma-header`, `.sind`/`.sind-wrap img.sind`, `.cred-logo`,
`.head img` de `verificar_credencial.html`, `header img` de
`plataforma.html`) perdieron el `background:#fff`/`border-radius`/`padding`
que traían — un PNG con fondo transparente ahora se ve transparente de
verdad. Si un sindicato quiere que su logo tenga un fondo de color, lo tiene
que subir ya con ese fondo incluido en el archivo. Excepción a propósito:
`.enc .logo-fallback` (el círculo con iniciales que se muestra cuando NO hay
logo cargado) conserva su fondo — no es un logo real, es un placeholder.
También se agregó `@media (max-width:600px)` a las clases que forman parte
del set de 76px (no a `.cred-logo` ni a `header img` de `plataforma.html`,
que quedaron fuera de esa unificación): en mobile bajan a 61px (76×0.8).

## Rediseño de interfaz
Sistema de diseño nuevo (`.claude/skills/diseno-mi-trabajo/SKILL.md`,
`static/marca.css`): portada del trabajador oscura, todo lo demás claro con
encabezado oscuro. 4 colores por sindicato en vez de 3 (ver "Decisiones
tomadas" en CLAUDE.md).

- **Portada nueva**: `templates/portada.html`, ruta `GET /app/inicio`. Login,
  registro y el selector de sindicato (`/app/elegir/{id}`, `/app/cambiar`) ahora
  redirigen ahí en vez de a `/app`. `/app` (Tu Recibo) NO cambió — sigue siendo
  la misma pantalla con sus 5 pestañas, la portada es una pantalla previa nueva,
  no un reemplazo. Tarjetas: Tu recibo, Mis aportes, Credencial (estado real,
  no placeholder — ya existe la feature), Capacitación ("próximamente").
  Sección Novedades (noticias del sindicato) y Beneficios (carrusel de
  descuentos) — ver secciones dedicadas más abajo, ninguna es ya placeholder.
- **Limitación conocida v1**: las tarjetas de la portada que no son "Tu recibo"
  linkean a `/app` sin saltar directo a la pestaña correspondiente (no hay
  deep-linking por URL a un tab de `trabajador.html` todavía).
- **admin.html y plataforma.html**: encabezado oscuro ahora usa `color_base`
  (antes usaba `color_primario`, que no estaba validado como oscuro). El resto
  de cada panel (tablas, formularios, tabs) sigue claro, sin cambios de fondo.
- Sin tocar: `validador.py`, `semaforo.py`, ninguna lógica de cálculo — el
  rediseño es 100% presentación + la columna `color_base`.

## Portada de /admin y /plataforma (2026-08-16)
Mismo patrón aplicado a los tres logins: una landing con tarjetas (vidrio +
grano + tipografía condensada, colores de marca) antes de entrar al panel
de siempre, que a su vez cambia su barra de pestañas por una tira
horizontal deslizable con ícono + texto chico. Ninguno de los paneles en
sí (los `<div class="panel">`/`<div class="ppanel">` y su lógica) cambió
de comportamiento — es 100% navegación + presentación, igual que el
rediseño del trabajador.

- **`/admin`** — `templates/admin_portada.html`, ruta `GET /admin/inicio`.
  Las 11 secciones (Reportes, Fórmulas, Conceptos, Trabajadores,
  Aprendizaje, Afiliados cotizantes, Noticias, Beneficios, Notificaciones,
  Trámites, Seccionales) ya no entraban en una sola línea de pestañas. El
  login de `/admin` redirige acá primero; tarjetas filtradas por `modulos`
  (mismo criterio que ya usaba la barra), Trabajadores y Seccionales
  siempre visibles, cada una linkea a `/admin#<panel>` reusando el
  deep-link por hash que ya existía en `admin.html` (`abrirDesdeHash()`).
  Encabezado "Hola, {{ primer_nombre }}" con el nombre del `UsuarioSindicato`
  logueado (no del sindicato, que ya está arriba en el `.enc`) — mismo
  patrón que la portada del trabajador. La tarjeta Trámites suma un globo
  rojo (`.badge-noleidas`, mismo componente que Notificaciones en la
  portada del trabajador) con `db.contar_tramites_nuevos()`: cuenta los
  trámites en estado `enviado` (recién presentados, el admin todavía no
  los tocó) de ese sindicato. Dentro de `/admin`, la barra de pestañas
  pasa a `.nav-strip` (una sola línea deslizable) + botón flotante
  "Inicio" al lado del "Salir" que ya existía. Los `RedirectResponse
  ("/admin#...")` de las rutas POST de cada acción no cambian — solo el
  login inicial cambió de destino.
- **`/plataforma`** — `templates/plataforma_portada.html`, ruta
  `GET /plataforma/inicio`, mismos colores que la marca de la plataforma
  (`color_primario` como base, sin un color_base aparte validado como
  oscuro: es una única instancia, no multi-tenant, no hace falta esa red
  de seguridad). 7 tarjetas: "Sindicatos" agrupa las 3 pestañas de alta/
  gestión (Sindicatos, Nuevo sindicato, Nuevo administrador — quedan
  dentro, en la tira de pestañas, pero comparten una sola tarjeta en la
  portada porque son todas gestión de sindicatos), más Cambiar clave,
  Marca de la plataforma, Configuración legal, Uso de IA, Recibos con
  alerta, Topes SS. Sin saludo por nombre (el login de plataforma es una
  clave compartida, no hay un usuario individual con nombre propio como
  en `UsuarioSindicato`). **Bug encontrado y corregido de paso**:
  `plataforma.html` NO tenía un `abrirDesdeHash()` genérico como
  `admin.html` — solo un caso especial para `#topes` (agregado durante la
  feature de Topes SS) — así que las tarjetas nuevas no abrían la pestaña
  correcta. Se generalizó ese bloque a cualquier `data-pp`, conservando el
  caso especial de los errores de topes.
- **Portadas independientes por rol**: `Sindicato.portada_clara`
  (trabajador) y `Sindicato.admin_portada_clara` (admin) son dos columnas
  separadas — un sindicato puede tener, por ejemplo, portada oscura para
  el trabajador y clara para el admin. Las dos se eligen desde `/plataforma`
  → "Sindicatos" (dos checkboxes independientes en el alta/edición).
  `ConfiguracionPlataforma.portada_clara` es una tercera, para la portada
  de `/plataforma` misma, elegida desde `/plataforma` → "Marca de la
  plataforma".

## Rediseño visual "modelo Nike" (COMPLETO)
Segunda vuelta de dirección visual, explorada primero en un Artifact fuera
del repo ("Portada en Dos Tonos") y aprobada por el usuario. Traduce algunos
principios de Nike (contraste tipográfico extremo, disciplina geométrica, una
sola idea de profundidad) a este contexto — **no** son elementos tomados
literalmente de Nike: vidrio/degradé en vez de fotografía, tipografía
condensada, grano sutil (guiño a imprenta/afiche gremial, no al modelo Nike).
Las 4 fases del plan, en main:

- **Fase A**: cimientos puramente aditivos en `static/marca.css` — fuente
  `Barlow Condensed` Bold alojada en `static/fonts/` (licencia SIL OFL, sin
  CDN externo, token `--fuente-display`, solo para títulos/encabezados — el
  cuerpo sigue en `system-ui`), clases de grano (`.grano-osc`/`.grano-clara`,
  SVG `feTurbulence` inline) y variantes vidrio (`.vidrio`/`.vidrio-claro`).
  De paso: `mimetypes.add_type("font/woff2", ".woff2")` en `main.py` —
  algunos Windows no traen ese tipo registrado y `StaticFiles` lo servía
  como `text/plain`.
- **Fase B**: `Sindicato.portada_clara` (bool, default `False`) — la portada
  del trabajador pasa a poder ser oscura (default, sin cambios) o clara,
  elegida por el admin de **plataforma** al dar de alta/editar un sindicato
  (checkbox "Portada clara" en `plataforma.html`, junto al grupo de
  módulos). El encabezado (`.enc`) sigue oscuro en las dos variantes — lo
  que cambia es el fondo del cuerpo y las tarjetas. **No** toca
  `_es_oscuro()`: `--marca-base` sigue siendo obligatoriamente oscuro
  siempre, en las dos variantes de portada.
- **Fase C**: `portada.html` — fondo con degradé radial (oscura) o papel
  (clara, según `marca.portada_clara`), vidrio en tarjetas/noticia-card,
  grano en `<body>`, condensada en el saludo y encabezados de sección.
  `.enc`/`.pad` suman `position:relative; z-index:1;` en `marca.css` para
  quedar por encima del grano (el pseudo-elemento del grano pinta encima
  del contenido estático si no se le da una capa propia).
- **Fase D**: pestaña Trámites de `trabajador.html` (listado "Mis trámites",
  selección de tipo, formulario dinámico, detalle) — mismo tratamiento:
  `.tram-box`/`.tram-box-enc` con vidrio + grano + condensada, clase nueva
  `.tram-item` (capa aparte de `.card`, que es compartida por otras
  pantallas de Tu Recibo — no se tocó `.card` en general).

El sun/moon toggle de modo claro/oscuro en tiempo real para el trabajador
quedó explícitamente pospuesto (no es parte de este plan) — lo que sí es
real es que la portada clara/oscura ahora es una decisión por sindicato,
tomada por plataforma, no un toggle del trabajador.

## Módulos habilitables por sindicato (Fase 1 de "Módulos + Notificaciones + Trámites")
El admin de **plataforma** elige, por sindicato, qué funcionalidades tiene
habilitadas — pensado para modelos comerciales distintos (no todos los
sindicatos van a adoptar todo). Catálogo fijo en `modulos.py` (`MODULOS`
dict + `MODULOS_INICIALES`, los 6 que ya existían antes de este sistema:
recibos, aportes, credencial, capacitacion, noticias, beneficios — más
`notificaciones` y `tramites`, agregados al catálogo ya mismo aunque sus
fases todavía no estaban implementadas). Se guarda como
`Sindicato.modulos_habilitados` (lista JSON, mismo patrón que
`Concepto.alias`).

- **Alta/edición de sindicato** (`/plataforma`): grupo de checkboxes
  (`.check-modulos`/`.chk-modulo` en plataforma.html), todos los
  `MODULOS_INICIALES` tildados por default en el alta. `editarSind()` los
  puebla con los datos reales del sindicato.
- **Qué controla**: en `portada.html` y en la tabbar de `trabajador.html`
  (`/app`), cada tarjeta/pestaña se envuelve en `{% if 'clave' in modulos %}`
  (contexto armado por `main._modulos_de(sid)`). En `admin.html`, cada
  `tab-btn` + su `panel-*` igual — **Trabajadores y Seccionales quedan
  SIEMPRE visibles**, no dependen de ningún módulo (son la base que usan
  los demás). Si "recibos" está apagado, `trabajador.html` ya no asume que
  esa es la pestaña default: el JS activa la primera pestaña habilitada que
  encuentra en el DOM.
- **El backend rechaza igual, no solo esconde el botón**: `main._exigir_modulo(sid, "clave")`
  (403) al principio de las rutas de Noticias, Beneficios y Aprendizaje —
  mismo criterio que ya usa `_destinos_validos` para seccionales ajenas.
- **Grandfathering**: la migración (`7c7be1978d90`) hace un `UPDATE` que le
  carga `MODULOS_INICIALES` a TODOS los sindicatos que ya existían — nadie
  perdió nada el día del deploy. El default de Python (`Field(default=[])`)
  es vacío a propósito: solo importa para sindicatos creados fuera del flujo
  normal de alta (tests, scripts) — `cargar_demo.py` y los tests pasan
  `modulos_habilitados=list(MODULOS_INICIALES)` explícito.

## Notificaciones (Fase 2 de "Módulos + Notificaciones + Trámites")
Mensajería dirigida del sindicato a un grupo de trabajadores. Modelos
`Notificacion` (mensaje + criterio + snapshot de cantidad) y
`NotificacionDestinatario` (una fila por CUIL, con `leida_en` — la lista de
destinatarios se FIJA al enviar, no se recalcula después). Se agregó
`Trabajador.cuit_empleador` (opcional, lo carga el admin) para poder
targetear "por empresa".

- **Criterios de destinatarios**: `cuil` (lista literal), `cuit_empleador`,
  `seccional` (solo aparece si el sindicato tiene seccionales cargadas), o
  `provincia`. `db.resolver_destinatarios(sindicato_id, criterio, valores)`
  es la única función que resuelve — la usan tanto el preview como el envío
  real, y solo matchea trabajadores ACTIVOS de ESE sindicato.
- **Flujo de envío en admin** (`/admin` → pestaña Notificaciones, solo si el
  módulo está habilitado): el botón "Vista previa" pega a
  `POST /admin/notificacion/preview` (no persiste, solo cuenta) y recién ahí
  aparece "Confirmar y enviar (N)" — el submit real (`POST /admin/notificacion`)
  incluye un adjunto opcional (imagen/PDF/Word, tope `MAX_ADJUNTO_NOTIFICACION`
  = 5 MB, `main._leer_adjunto_notificacion`). El listado de enviadas muestra
  leídos/total por fila; "Ver" abre el detalle de destinatarios (reusa el
  `#modal-recibo-overlay` compartido con Reportes/Afiliados cotizantes,
  poblado por fetch en vez de copiar un `<tr>` oculto).
- **UI trabajador** (`portada.html`): tarjeta "Notificaciones" con
  `#badge-notif` (rojo, oculto si no hay pendientes) — el conteo inicial
  viene server-side (`db.contar_notificaciones_no_leidas`, evita el flash de
  "0"). El click abre un modal (`abrirNotificaciones()`) que trae la lista
  vía `GET /api/mis-notificaciones`; cada card es un acordeón simple —
  expandirla (`toggleNotificacion`) marca leída en el momento
  (`POST /api/notificacion/{id}/leer`) y decrementa el badge en vivo, sin
  recargar. **Estética propia (2026-08-14)**: a diferencia de los demás
  modales de la portada (perfil/noticia/beneficio/acerca, que se quedan con
  el estilo oscuro compartido `.modal-hoja` de marca.css porque conviven con
  el fondo oscuro de la portada), el de Notificaciones usa clases propias
  (`.modal-notif-caja`/`.modal-notif-enc`/`.modal-cerrar-clara`, definidas
  en el `<style>` de portada.html): fondo blanco para el contenido, encabezado
  y acentos (remitente sin leer, links, "Ver adjunto") con los colores de
  marca del sindicato (`var(--marca-base)`/`var(--marca-primario)`/
  `var(--marca-acento)`) en vez de los tokens oscuros `--sup-1`/`--sobre-base`.
  El texto pasa por `_texto_con_links` (mismo autolink+escape que
  Noticia/Beneficio) antes de inyectarse como HTML.
- **Aislamiento**: `marcar_notificacion_leida` solo toca la fila
  `(notificacion_id, cuil)` exacta — el CUIL sale de la cookie de sesión del
  trabajador, nunca de un parámetro que pueda falsearse. Un trabajador en
  pluriempleo solo ve las notificaciones del sindicato que tiene activo en
  ese momento (mismo filtro `sindicato_id` que ya usan Noticias/Beneficios).
- **Adjunto**: no es público como el logo — `GET /notificacion-adjunto/{id}`
  chequea que quien pide sea el admin del sindicato que la mandó, o un
  trabajador que sea destinatario real (403 para cualquier otro).
- Trámites (Fase 3) reusa `db.crear_notificacion(..., origen="sistema")`
  directo (`main._notificar_cambio_tramite`) para avisar automáticamente
  cuando un trámite cambia de estado — el campo `Notificacion.usuario_id` es
  `Optional` a propósito para ese caso (no hay un admin humano detrás). No
  hizo falta una función `_enviar_notificacion_sistema` aparte, como se
  había anticipado al cerrar la Fase 2 — `crear_notificacion` ya admite
  criterio="cuil" con un único destinatario sin cambios.

## Trámites (Fase 3 de "Módulos + Notificaciones + Trámites")
Formularios dinámicos que el sindicato define y el trabajador completa, con
seguimiento por número de expediente. 6 tablas nuevas: `TipoTramite` (con
sus `CampoTramite`, orden + tipo_dato texto/numero/fecha/archivo + reglas de
longitud/decimales/tipos de archivo/obligatoriedad), `Tramite`,
`RespuestaTramite` (lo que cargó el trabajador, un `CampoTramite` = una
fila), `NotaTramite` (ida y vuelta admin↔trabajador, con adjunto opcional
de cada lado), `TramiteLog` (tabla de log explícita — decisión tomada en el
plan, no una vista derivada; `db._log_tramite()` es el único punto que
escribe ahí, llamado desde alta/cambio de estado/cada nota).

- **Número de expediente**: `{código sin espacios}-{año}-{secuencial de 6
  dígitos}`, correlativo por `tipo_tramite_id` (NO se reinicia por año
  aunque el año quede impreso) — se genera y persiste en la misma
  transacción que crea el `Tramite`, con reintento ante colisión (mismo
  patrón que `db.generar_codigo_credencial`).
- **Constructor de tipos de trámite** (`/admin` → pestaña Trámites → sub-
  pestaña "Tipos de formulario"): el admin arma los campos en un builder
  client-side (agregar/quitar/subir/bajar, cada uno con su `tipo_dato` y
  reglas propias) que serializa a `campos_json` (un solo POST a
  `/admin/tramite-tipo` da de alta el tipo Y todos sus campos). Editar un
  tipo **reemplaza** sus campos enteros (no hace merge campo por campo) —
  es el mismo modelo mental que editar un formulario de Google. Borrar un
  tipo con trámites ya presentados está bloqueado (`db.borrar_tipo_tramite`
  devuelve False); la alternativa es desactivarlo (`activo=False`) desde el
  mismo form de edición.
- **Envío del trabajador** (`POST /api/tramite`): los campos vienen con
  nombre dinámico (`campo_{id}` / `archivo_{id}`, uno por `CampoTramite`
  del tipo elegido), así que la ruta lee `await request.form()` crudo en
  vez de declarar parámetros fijos — no hay otra forma de aceptar un
  esquema que varía por tipo de trámite. Valida obligatorios, longitud
  exacta/máxima, formato numérico y extensión de archivo permitida
  server-side ANTES de persistir (el formulario del cliente valida lo
  mismo, pero eso es solo UX — la ruta es la que realmente decide).
- **Estados**: `iniciado → en_tratamiento → respondido → espera_info →
  terminado` (`db.ESTADOS_TRAMITE`/`ESTADOS_TRAMITE_LABEL` -- el primer
  estado se llamaba "enviado" hasta el 2026-08-16, renombrado a "iniciado"
  con migración de datos). Cambiar el estado o agregar una nota **desde el
  admin** dispara automáticamente una Notificacion `origen="sistema"` al
  trabajador (Fase 2); una nota **del trabajador** NO se auto-notifica (no
  tiene sentido notificarse a sí mismo) — probado explícitamente en
  `test_tramites.py`. **`terminado` es un estado final**: ni
  `db.cambiar_estado_tramite` ni `db.agregar_nota_tramite` (de cualquiera de
  los dos lados) aceptan más cambios sobre un trámite ya terminado -- ambas
  funciones devuelven `False` (main.py lo traduce a 400 con mensaje
  explícito); la UI (admin.html y trabajador.html) oculta el selector de
  estado y la caja de notas cuando `estado === 'terminado'`, en vez de
  dejarlos habilitados para que el servidor los rechace igual.
- **UI trabajador** (`trabajador.html`, 6ta pestaña "Trámites", + tarjeta en
  `portada.html`): landing con "Mis trámites" + consulta por número de
  expediente → elegir tipo → formulario dinámico (un input por campo, según
  `tipo_dato`) → al enviar, salta directo al detalle del trámite recién
  creado (no a una pantalla de "gracias" genérica). El detalle es el mismo
  para "Mis trámites" y para la consulta por expediente: estado, respuestas
  presentadas, thread de notas con caja de respuesta, historial. La
  consulta por expediente NO es pública — pide sesión de trabajador y el
  CUIL de la sesión tiene que coincidir con el dueño del trámite
  (`GET /api/tramite/{numero}`).
- **UI admin**: sub-pestaña "Ver trámites" (primera, antes "Trámites
  recibidos" iba segunda -- reordenado el 2026-08-16 porque es la que se
  usa en el día a día; "Crear formularios", antes "Tipos de formulario",
  quedó segunda) con filtro por CUIL/N° de expediente/estado (JS propio, no
  reusa `aplicarFiltro` porque ese helper no compone bien con un filtro por
  `<select>` además de los de texto) y un modal de detalle que permite
  cambiar el estado y agregar notas sin salir de la pestaña — al confirmar,
  refresca el modal Y la fila de la tabla en el mismo re-render
  (`refrescarTramiteDetalle`), sin recargar la página. La pestaña "Ver
  trámites" lleva el mismo globo rojo (`.badge-noleidas`) que ya usaba la
  tarjeta de la portada de admin, contando `db.contar_tramites_nuevos` (
  estado `iniciado`, el admin todavía no lo tocó).
- **Quirk de implementación evitado a propósito**: las sub-pestañas de
  Trámites usan sus propias clases CSS (`.tramite-subtab`/`.tramite-
  subpanel`), NO las mismas `.subtab`/`.subpanel` que ya usa Trabajadores
  — ese listener es global (`querySelectorAll('.subtab')` sin scope), así
  que compartir la clase habría hecho que cambiar de sub-pestaña en
  Trámites también desactivara la sub-pestaña activa de Trabajadores.
  Mismo cuidado en el `<script>`: cualquier inicialización a nivel de
  módulo que toque un elemento del panel de Trámites está guardada con un
  chequeo `if (document.getElementById(...))`, porque el panel entero no
  existe en el DOM cuando el sindicato no tiene el módulo habilitado — un
  acceso sin guardar ahí rompe TODO el `<script>` de admin.html a partir de
  esa línea, no solo la función de Trámites.
- **Bug real encontrado y corregido (2026-08-14)**: los campos tipo
  "archivo" del formulario dinámico de trabajador.html se guardaban bien
  del lado del admin, pero el trabajador no veía ninguna forma de subir el
  archivo — solo la etiqueta. Causa: `input[type=file] { display:none; }`
  es una regla GLOBAL de trabajador.html (pensada para el flujo de Tu
  Recibo, que dispara el input oculto con un `<label class="btn" for=...>`
  estilizado) y también ocultaba, sin querer, los inputs de archivo
  generados dinámicamente para Trámites. Se arregló agregando el mismo
  patrón label+input oculto (con nombre de archivo mostrado aparte) tanto
  al campo tipo "archivo" del formulario como al adjunto de la respuesta
  del trabajador a una nota.
- **Rediseño "recuadro" (2026-08-14)**: las pantallas de Trámites en
  trabajador.html (elegir tipo, formulario dinámico, detalle/consulta) se
  reorganizaron en un componente `.tram-box` — encabezado con
  `var(--marca-base)` (mismo criterio que el resto de la app: header oscuro
  con el color del sindicato) y cuerpo de fondo claro, con los campos/filas
  ocupando el ancho completo del recuadro de forma consistente. Los inputs
  de texto/número/fecha comparten la clase `.tram-input` (antes no tenían
  `width:100%` explícito y quedaban angostos).
- **Tipo de campo "Selección fija" (2026-08-16)**: `CampoTramite.opciones`
  (columna nueva, string, valores separados por coma) además de
  `tipo_dato="seleccion"`. El admin las carga en el mismo input que ya
  usaba "Tipos de archivo" en el constructor de campos (reusa el slot en
  vez de sumar una columna más a una fila ya densa de 9-10 campos --
  `admin.html::renderCamposTramite` cambia el placeholder/target según el
  `tipo_dato` elegido). El trabajador ve un `<select>` con esas opciones
  (`trabajador.html::campoInputHtml`). Validación server-side en
  `main.api_enviar_tramite`: el valor recibido tiene que estar en la lista
  de opciones (si hay opciones cargadas), igual que hoy se valida longitud/
  tipo de archivo para los otros `tipo_dato`.
- **Cebra en el historial (2026-08-16)**: `.tramite-log-item` (admin.html)
  y `.tram-log-list .fila` (trabajador.html) alternan un tinte muy leve
  (`color-mix(... 6%, transparent)`) entre dos colores de marca del
  sindicato en vez de un fondo plano, para separar cada paso del historial
  de un vistazo. El punto del timeline (`::before`) no se movió: el tinte
  se logró con padding, no con margin, así el marcador circular sigue
  centrado en la línea vertical.
- **Globo del badge cortado por el borde de la tarjeta (fix 2026-08-16)**:
  `.badge-noleidas` (notificaciones en portada.html, trámites en
  admin_portada.html) se posicionaba `absolute` DENTRO de `.acceso`, que
  tiene `overflow:hidden` (necesario para el brillo/vidrio de la tarjeta)
  — el globo quedaba recortado en el borde en vez de sobresalir. Fix: un
  `<div class="acceso-badge-wrap">` (sin `overflow:hidden`) envuelve la
  tarjeta, y el badge pasa a ser hermano de `.acceso` dentro de ese wrap,
  no hijo. De paso, 30% más grande (antes 19px/10.5px de fuente, ahora
  25px/13.5px) en los dos lugares donde aparece, más el mismo globo nuevo
  agregado a la sub-pestaña "Ver trámites" de `/admin`.

## Fondo de los logins (2026-08-16, vidrio agregado 2026-08-17)
Los 3 logins (`admin_login.html`, `plataforma_login.html`,
`trabajador_login.html` -- NO `elegir_sindicato.html` ni
`verificar_credencial.html`, que no son pantallas de login) cambiaron el
fondo de `.caja` de blanco liso a gris medio (`#9ea39e`) con la misma
textura de grano inline (`feTurbulence` en un `::before`, `.caja > *` con
`z-index:1` para quedar por encima) que ya usa `marca.css` en la portada
-- acá va inline porque estas 3 pantallas son standalone, no importan
`marca.css`. El logo de plataforma (`.logo-recuadro`) se agrandó un 40%
(76px→106px) **solo en estas 3 pantallas**, y el 2026-08-17 se le sumó
otro +40% en desktop (106px→148px, mobile se queda en 85px) -- en el
login es lo único que hay para mirar. En el resto de la app (headers de
admin.html/trabajador.html, etc.) el tamaño de 76px unificado no cambió.

**Vidrio (2026-08-17)**: `.caja` pasó de fondo plano a degradé
(`linear-gradient(155deg, #a8ada8, #8d928c)`) + brillo diagonal
(`::after`, mismo patrón que `.vidrio` de marca.css) -- "vidrio sutil",
la opción que el usuario eligió entre tres mockups mostrados antes de
implementar (los otros dos teñían el gris con el color del sindicato o
usaban un degradé más oscuro/dramático; se descartaron). El grano
(`::before`) y el degradé/brillo (`::after`) comparten `z-index:0`, el
contenido real queda en `z-index:1` (`.caja > *`) -- mismo criterio que ya
usa `.grano` en marca.css para que el contenido no quede tapado. Se sumó
además `@font-face` de Barlow Condensed (la misma fuente condensada que ya
usa la portada, referenciada por URL server-relativa ya que estas 3
pantallas no importan marca.css) para el `<h1>` de `plataforma_login.html`
(único de los 3 que tiene título) -- queda centrado y en la fuente
condensada. `admin_login.html`/`trabajador_login.html` no tienen `<h1>` y
no se les agregó uno (no era parte del pedido, solo centrar el que ya
existiera).

**Pulido posterior (2026-08-17)**: el degradé de `.caja` pasó de
`#a8ada8 → #8d928c` a `#bfc3bf → #9ea29d` -- se calculó aclarando el punto
medio del degradé un 20% hacia blanco y agrandando un 20% la distancia
entre los dos extremos respecto a ese punto medio (no un simple +20% por
canal), para que el pedido "20% más claro" y "20% más de contraste" fueran
cambios independientes y no se cancelaran entre sí.

**Logo el doble de grande en mobile, +50% en desktop (2026-08-25)**:
`.logo-recuadro` pasó de 148px→222px en desktop y de 85px→170px en mobile,
en las 4 pantallas de login reales (`admin_login.html`,
`empresa_login.html`, `plataforma_login.html`, `trabajador_login.html`) --
**no** en `elegir_sindicato.html`/`elegir_sindicato_empresa.html`, que no
son logins (son el selector de sindicato/empresa post-login en pluriempleo)
y quedaron en su tamaño propio (76px/61px, el unificado del resto de la
app). Verificado que 222px entra sin desbordar dentro de `.caja`
(`max-width:380px`, padding 30px por lado → ~320px de ancho interno).

## Constructor visual de Trámites (2026-08-16)
El pedido original era un editor de lienzo libre (drag X/Y) para maquetar
el formulario antes de publicarlo -- se evaluó y se descartó por costo
(ver "Pendientes" en CLAUDE.md, punto 4). En su lugar, tres piezas más
livianas que resuelven el mismo problema real (un campo SI/NO no debería
ocupar todo el ancho de la pantalla):

- **`CampoTramite.ancho`** (columna nueva: `completo`|`mitad`|`tercio`,
  default `completo`). El formulario del trabajador (`trabajador.html`)
  y la vista previa de admin usan la MISMA grilla CSS de 12 columnas
  (`#tram-form-campos`/`.tram-preview-grid { grid-template-columns:repeat(12,1fr) }`,
  clases `.tp-completo/.tp-mitad/.tp-tercio` con `grid-column:span
  12/6/4`) -- dos campos "mitad" seguidos quedan uno al lado del otro
  solos, sin que el admin tenga que calcular nada. En mobile (`max-width:
  600px`) mitad/tercio colapsan a ancho completo -- no tiene sentido un
  campo angosto en una pantalla de celular.
- **Reordenar arrastrando** (`admin.html::renderCamposTramite`): cada fila
  del constructor es `draggable="true"` con handlers HTML5 nativos
  (`dragstart`/`dragover`/`drop`/`dragend`, sin librería externa, mismo
  criterio del proyecto de no depender de CDNs) -- clases `.arrastrando`/
  `.sobre-drop` dan feedback visual. Los botones ↑/↓ de antes se
  mantuvieron como fallback accesible (teclado/lector de pantalla), no se
  sacaron.
- **Vista previa en vivo** (`#tt-vista-previa`, `renderVistaPreviaTramite()`):
  reproduce con inputs deshabilitados (`pointer-events:none`) exactamente
  cómo va a verse el formulario real -- misma función de mapeo tipo_dato→
  HTML que usa el trabajador, no una aproximación aparte. Se re-renderiza
  en cada cambio (agregar/quitar/reordenar/editar un campo).

**Cuatro tipos de campo nuevos** (`CampoTramite.tipo_dato`), sumados a los
que ya había (texto/numero/fecha/archivo/seleccion):
- `separador`: raya horizontal (`<hr>`), pseudo-campo sin respuesta -- es
  el único `tipo_dato` sin etiqueta obligatoria (`main._campos_tramite_validos`
  la exceptúa explícitamente) y `main.api_enviar_tramite` lo salta al
  principio del loop, antes de cualquier otro chequeo.
- `booleano`: checkbox Sí/No. **Nunca bloquea por obligatorio** -- un
  checkbox sin marcar es una respuesta válida ("No"), no un campo vacío;
  el value que persiste es literalmente el string `"Sí"`/`"No"`.
- `opcion_unica`: radio buttons, una sola opción -- misma validación
  server-side que `seleccion` (el valor tiene que estar en `opciones`),
  solo cambia el widget (radio en vez de `<select>`).
- `multiple`: checkboxes, cero o más opciones -- el form manda varias
  entradas con el mismo `campo_{id}`, `main.py` las lee con
  `form.getlist()` (no `form.get()`) y valida cada una contra `opciones`;
  se persisten unidas con `", "` en un solo `RespuestaTramite.valor_texto`
  (no una fila por opción marcada -- simplifica el modelo, ya alcanza para
  mostrar y para el historial).
- `opcion_unica`/`multiple`/`seleccion` comparten la columna `CampoTramite
  .opciones` (mismo formato: separadas por coma) -- en el constructor de
  admin, el mismo input reutiliza el slot que antes solo mostraba "Tipos
  de archivo" (`TIENE_OPCIONES_TRAMITE` decide qué placeholder/campo
  destino usar), no se agregó una columna nueva al layout ya denso del
  constructor.
- **Globo del "Ver trámites" en vivo (2026-08-17)**: antes se calculaba
  server-side solo al renderizar `/admin` -- si el panel quedaba abierto y
  llegaba un trámite nuevo, el globo se quedaba desactualizado hasta
  recargar. `GET /admin/tramites-nuevos-cantidad` (payload mínimo: un
  número) + `setInterval` cada 30s en admin.html actualizan el globo sin
  recargar la página. Solo corre si el sindicato tiene el módulo
  `tramites` habilitado (`{% if 'tramites' in modulos %}` envuelve el
  `setInterval`, no tiene sentido pedir el endpoint si el panel de
  Trámites ni siquiera existe). `actualizarBadgeTramitesNuevos()` crea o
  saca el `<span class="badge-noleidas">` del DOM según haga falta (el
  span ni existe si `tramites_nuevos` era 0 al renderizar la página, así
  que no alcanza con actualizar texto -- hay que poder crear el elemento
  también). Alcance a propósito acotado a `/admin` (no a la portada de
  admin ni a otras pantallas): es la pantalla que el pedido describía como
  la que se queda abierta.

## Ayuda contextual (ícono "H")
Patrón para textos de ayuda largos (varias oraciones explicando qué
significa cada campo de un formulario) que antes vivían como un
`<p class="muted">` metido en el medio de la pantalla, ensuciándola. Se
sacan del flujo normal y se mueven a un overlay que se abre con un botón
flotante -- mismo lenguaje visual que `.btn-cerrar`/`.btn-home` (círculo
oscuro, ícono/glifo blanco), agregado como `.btn-ayuda` (`right:128px` en
admin.html, 54px a la izquierda de `.btn-home` que está en `right:74px`).
El glifo es la letra "H" en `--fuente-display`, no un ícono SVG dibujado a
mano.

- **Un solo botón, generalizado (2026-08-17)**: originalmente
  `#btn-ayuda-tramites` era un botón fijo, exclusivo de Trámites. Se
  generalizó a un único `#btn-ayuda` reutilizado por cualquier pestaña/
  sub-pestaña con ayuda larga -- `contextoAyudaActual()` mira qué
  `.tab-btn` está activo (y, si es Trámites, qué `.tramite-subtab`) y
  devuelve la clave de `AYUDA_CONTENIDO` que corresponde (o `null` si esa
  pantalla no tiene ayuda); `actualizarBtnAyuda()` aplica esa clave al
  botón (mostrar/ocultar + qué `abrirAyuda()` dispara el click) y se llama
  desde los dos ejes de navegación que existen (el handler de `.tab-btn` y
  `cambiarSubTramite()`). Sumar una ayuda nueva en otra pantalla es
  agregar una clave a `AYUDA_CONTENIDO` + una rama en
  `contextoAyudaActual()` -- ya no hace falta un botón/id nuevo por
  pantalla.
- **Contenido con secciones, no un párrafo único (2026-08-17)**: cada
  entrada de `AYUDA_CONTENIDO` tiene `titulo` + `secciones` (lista de
  `{titulo, texto}`), y `abrirAyuda()` arma el overlay como un `<h3>`
  (título general) seguido de un `<h4>`/`<p>` por sección -- mejora sobre
  la primera versión (Trámites), que era un único párrafo largo sin
  subdivisiones, con redacción más telegráfica. Tres pantallas cargadas
  hoy: `conceptos` (genérico vs. por empleador -- el texto que antes vivía
  como `<p class="muted">` en la pestaña Conceptos, ahora solo en la
  ayuda), `formulas` (vigencia por período + "Sujeto a tope" -- los dos
  párrafos largos que antes vivían sueltos arriba de la tabla de
  Fórmulas), y `tramites-tipos` (Código/Longitud exacta/Tipos de archivo
  y Opciones/Orden y ancho -- la explicación del constructor de Trámites,
  reescrita con las mismas secciones separadas). El campo "Código" de un
  tipo de trámite (el prefijo del número de expediente) es texto libre a
  propósito -- no se agregó validación de formato, solo la explicación de
  qué hace ese campo en la ayuda.
- **Overlay compartido**: `#overlay-ayuda`/`#overlay-ayuda-contenido`,
  reutilizado por cualquier `abrirAyuda(clave)` -- no hay un overlay por
  cada ayuda, uno solo que cambia de contenido.
- Quedan afuera, evaluadas y descartadas a propósito: las ayudas largas de
  varias pantallas de `/plataforma` (marca de la plataforma, tokens de IA,
  recibos con alerta, Topes SS) -- el patrón ya generalizado hace que
  sumarlas sea barato cuando se pida, pero no se tocó esa pantalla en esta
  pasada (el pedido fue puntual sobre admin.html).

## Logo y firma del sindicato: preview al editar + cache-busting (2026-08-17)
Bug real reportado: al editar un sindicato desde `/plataforma` → "Sindicatos",
el form no mostraba el logo ni la firma ya cargados -- no había forma de saber,
parado en el form de edición, si el sindicato ya tenía uno o si el archivo que
se acababa de subir había reemplazado al anterior. Además, a veces la imagen
nueva no se veía reflejada en el resto de la app después de guardar.

- **Preview faltante**: se agregaron dos bloques (`#sind-logo-preview`/
  `#sind-firma-preview` en `plataforma.html`, ocultos por default) con la
  imagen actual + una leyenda ("Logo actual -- subí uno nuevo para
  reemplazarlo"), justo arriba de cada `<input type=file>`. `editarSind()`
  los puebla y los muestra solo si `s.logo`/`s.firma` están tildados (el
  payload de cada fila, `i.s | tojson`, ahora incluye esos dos flags);
  `resetSindForm()` los vuelve a ocultar al pasar a modo "alta". El `src`
  usa `Date.now()` como sello de cache (no el tamaño del archivo): fuerza
  a pedirle la imagen al servidor cada vez que se abre el form de edición,
  así siempre se ve la versión actual, no una vieja cacheada por el
  navegador.
- **La imagen a veces no se actualizaba en el resto de la app -- causa
  real**: `/logo/{id}` y `/firma/{id}` (main.py) devuelven
  `Cache-Control: public, max-age=3600`, pero la URL era SIEMPRE la misma
  (`/logo/{id}`) antes y después de reemplazar el archivo -- el navegador
  seguía sirviendo la imagen vieja desde su caché hasta que expiraba sola,
  sin importar que el admin acabara de subir una nueva. Fix: `db.marca_sindicato()`
  ahora devuelve `logo_v`/`firma_v` (el largo en bytes del binario
  guardado) y cada `<img>` que pinta el logo/firma de un sindicato
  (`admin.html`, `admin_portada.html`, `portada.html`, `trabajador.html`
  x3, `verificar_credencial.html`, más el ícono chico del listado de
  `/plataforma`) le suma `?v={{ marca.logo_v }}` a la URL -- al cambiar el
  archivo cambia el largo, cambia la URL, y el navegador la trata como una
  imagen distinta en vez de reusar la cacheada. No se tocó el
  `Cache-Control` de las rutas (sigue siendo válido: como la URL ya es
  única por versión, cachear cada una por una hora no tiene contra).
- Mismo patrón (`Cache-Control:max-age=3600` sin sello de versión en la
  URL) existe también en `/logo-plataforma`, `/noticia-imagen/...` y
  `/beneficio-imagen/...` -- no se tocaron en esta pasada porque no hubo
  reporte de bug ahí, pero valdría aplicarles el mismo fix si aparece el
  mismo síntoma.

## Pulido visual: barra fija, QR, login, vista previa de Trámites (2026-08-17)
Cinco ajustes puntuales de usabilidad reportados juntos, sin relación
funcional entre sí.

- **Barra de pestañas fija (`/admin`, `/plataforma`)**: `header` ya era
  `position:sticky; top:0`, pero `.nav-strip` (la tira de pestañas debajo)
  no lo era -- al scrollear el contenido, la tira de navegación
  desaparecía de la pantalla junto con el resto. Fix: un wrapper nuevo
  `.app-bar-fija` (`position:sticky; top:0`) engloba `<header>` +
  `<nav class="nav-strip">` (más los botones flotantes y el overlay de
  ayuda que quedan en el medio en el HTML, todos con `position:fixed` así
  que no les afecta estar anidados adentro) -- así los dos se pegan juntos
  como un solo bloque, sin tener que calcular a mano la altura del header
  (que varía por breakpoint). `header` perdió su `position:sticky` propio,
  ahora lo hereda del wrapper. Mismo patrón en los dos templates.
- **QR de la credencial +25% (`trabajador.html`)**: `.cred-qr svg` pasó de
  64px a 80px -- se reportó difícil de leer/escanear al tamaño anterior.
  Sin cambios en el layout de `.cred-inferior` (flex con `flex-shrink:0`
  en el QR), el espacio ya alcanzaba.
- **Vista previa de Trámites prolija (`admin.html`)**: la vista previa
  vivía con su propio set de clases (`.tp-campo`, inputs con
  `color:var(--gris)` y padding/font-size más chicos) que se había ido
  desalineando de cómo se ve el formulario real en `trabajador.html`
  (`.tram-input`/`.campo-tram`/`.campo-tram-opcion`/`.campo-tram-bool`) --
  de ahí que "en producción se ve bien" pero la vista previa no. Fix: la
  vista previa pasa a usar EXACTAMENTE las mismas clases que
  `trabajador.html` (duplicadas en el `<style>` de `admin.html`, que no
  importa el de trabajador), incluyendo la grilla `gap:0 12px` +
  `margin-bottom` por campo en vez de un `gap` uniforme. Los inputs siguen
  con `disabled` (no interactivos) pero con `:disabled { opacity:1; ... }`
  para que no se vean grisados por el estilo nativo del navegador -- si
  no, aunque las clases coincidieran, se seguirían viendo "apagados"
  respecto a la versión real.
- **Referencia visual al arrastrar un campo + cabecera de columnas
  (`admin.html`)**: dos mejoras de descubribilidad para el constructor de
  campos, que ya tenía ancho (mitad/tercio) y reordenar arrastrando pero
  no era obvio ni qué columna hacía qué ni dónde iba a caer una fila
  soltada. (1) `.campo-tramite-fila.arrastrando` ahora se "levanta" con
  sombra + `scale(.99)` en vez de solo bajar opacidad, y
  `.sobre-drop` (la fila sobre la que se está por soltar) pasa de un
  borde de 2px casi invisible a 3px en el color de acento del sindicato +
  sombra -- referencia gráfica de dónde va a caer. (2)
  `.campos-tramite-cabecera` es una fila de etiquetas chicas (Etiqueta /
  Tipo / Long. máx. / Long. exacta / Decimales / Opciones o archivo /
  Ancho) alineada con las mismas columnas flex que usa cada
  `.campo-tramite-fila`, oculta cuando la lista está vacía
  (`renderCamposTramite()` la muestra/oculta) -- así la columna "Ancho"
  (que ya elegía mitad/tercio) queda identificada todo el tiempo, no solo
  cuando se abre el `<select>`.

## Topes de base imponible (jubilación, INSSJP, obra social)
El validador aplicaba el % de cada aporte sobre la base remunerativa
completa del recibo, sin el tope máximo ni el piso mínimo de la base
imponible de la seguridad social (art. 9 Ley 24.241) — todo trabajador que
superaba el tope recibía discrepancias falsas. Corregido en la rama
`topes-base-imponible` (4 fases).

- **Modelo**: tabla nueva `TopeBaseImponible` (db.py) — **nacional, sin
  `sindicato_id`**, un solo valor rige para toda la plataforma, administrada
  desde `/plataforma` → pestaña "Topes SS". Campos: `vigencia_desde`
  ("AAAA-MM", sin fecha_hasta — cada fila rige hasta que empieza la
  siguiente), `tope_maximo`, `base_minima`, `estado`
  (`verificado`/`derivado`/`por_verificar`/`SOSPECHOSO`) y `fuente`. Se
  siembra desde `data/topes_ss.csv` (78 vigencias, enero 2015 a agosto
  2026 — 2022/2023/2024 con cobertura mensual completa desde 2026-08-16,
  antes eran filas sueltas de muestra) vía `db.sembrar_topes_si_vacio()`,
  llamada desde `init_db()` —
  mismo criterio que el seed histórico de AEFIP, corre en cada arranque
  tanto en SQLite local como en Postgres/Render.
- **`Formula.sujeto_a_tope`** (bool, default `False`): marca por fórmula
  si está sujeta al tope, editable por el admin del sindicato en `/admin`
  → Fórmulas. Por defecto `True` solo en jubilación/INSSJP/obra social al
  autocargarse (`db.crear_conceptos_universales`); la migración también
  marcó `sujeto_a_tope=true` en las fórmulas de esos 3 códigos que ya
  existían en sindicatos previos a este cambio (grandfathering — sin eso
  el fix no corregía nada para nadie hasta tildar el checkbox a mano).
- **Motor** (`validador.py`): `tope_vigente_en()` busca, entre los topes
  con `vigencia_desde <= período del recibo`, el de vigencia más reciente
  (sin fallback al más cercano si no hay ninguno). Para las fórmulas
  `sujeto_a_tope`, se evalúa con `base_remunerativa` recortada a
  `min(max(base, base_minima), tope_maximo)`; el resto sigue con la base
  completa. Sin tope cargado para el período, o con el tope `SOSPECHOSO`,
  se evalúa igual (no se salta el chequeo) y se agrega una `alerta`
  avisando que el resultado puede no ser confiable. Cuando una fórmula
  `sujeto_a_tope` termina en discrepancia, el `detalle` suma en lenguaje
  llano la aclaración de que puede deberse a liquidaciones múltiples/
  pluriempleo en el mismo mes (la app analiza un recibo a la vez, no puede
  descartarlo) y, si se aplicó el piso mínimo, también la de jornada
  parcial/mes incompleto (no se toca `extractor.py`: sin campo de días
  trabajados en lo que ya extrae la IA, esta aclaración se agrega siempre
  que se dé la condición, no se intenta proporcionar el mínimo).
- **Validación al guardar un tope**: si el valor es menor al del período
  anterior (no debería pasar, los topes solo suben), el panel de
  plataforma pide confirmación explícita antes de guardar — chequeado en
  el cliente (JS) y de nuevo en el servidor (`/plataforma/tope`).
- **Formato de los montos, a propósito distinto del resto de la app
  (2026-08-16)**: `tope_maximo`/`base_minima` en el panel "Topes SS" se
  escriben **sin punto de separador de miles, con coma para los
  decimales** (ej. `4594798,23`) — convención argentina. El campo es
  `type="text"` (no `type="number"`: el input nativo del navegador no
  acepta coma como decimal, por eso al principio "no dejaba cargar" un
  valor). `main._parse_numero_tope()` es quien valida/convierte del lado
  del servidor — un punto en el texto se rechaza (`?error=topeformato`)
  en vez de adivinar si era separador de miles o decimal. El listado
  también se muestra en ese formato (no con `'{:,.2f}'`, que da al revés:
  coma de miles y punto decimal).
- **Orden del listado (2026-08-16)**: simple, por `vigencia_desde`
  descendente (el más nuevo primero) — no hay reordenamiento por
  prioridad; cuáles conviene revisar se ve por el chip de color del
  estado, no por la posición en la tabla.

**Mantenimiento mensual obligatorio**: ANSES actualiza el tope y la base
mínima todos los meses (Decreto 274/2024, movilidad/IPC) — hay que cargar
el valor nuevo en `/plataforma` → "Topes SS" cada mes para que el chequeo
de ese período funcione. **Ya no quedan valores `SOSPECHOSO`**: los 14
que la discontinuidad original (detectada en el CSV entre febrero y marzo
2026) había dejado marcados, de enero 2025 a febrero 2026, se corrigieron
en dos tandas con datos reales aportados por el sindicato (2026-08-15,
2026-08-16) y quedaron `verificado`. Siguen habiendo vigencias
`por_verificar` (las más antiguas, previas a 2025) — menor urgencia porque
no hay ninguna inconsistencia detectada en ellas, a diferencia de las que
eran `SOSPECHOSO`.

### La explicación del tope se ofrecía también cuando el recibo retenía de MÁS (2026-09-14)

Encontrado por Sd escaneando un recibo sintético de julio 2025: los tres
aportes daban discrepancia y la app cerraba con "puede deberse a que tuviste
más de un recibo este mes y el tope se alcanzó entre los dos". Pero el recibo
retenía **de más**, no de menos, así que esa explicación era imposible.

La causa: la alerta `tope_posible_explicacion` se enganchaba a *cualquier*
discrepancia de una fórmula `sujeto_a_tope`, sin mirar el signo. `dif` ya se
calculaba tres líneas antes y no se usaba para decidir. **Un tope alcanzado
entre dos recibos solo puede hacer que un empleador retenga de MENOS** — la
base se recorta, nunca se agranda. Ofrecerla hacia el otro lado no es un
mensaje inexacto: es tranquilizador justo en el caso en que al trabajador le
descontaron de más y conviene que consulte.

Números del caso, que además muestran que el motor hacía bien su parte: el
tope de julio 2025 es 3.385.490,05 (`data/topes_ss.csv`, Res. ANSES
251/2025), y los "esperado" que mostraba la pantalla eran exactamente su 3%
(101.564,70) y su 11% (372.403,91). O sea **la app topeó y el recibo no**:
calculó los aportes sobre el sueldo completo, 167.759,69 de retención en
exceso.

Lo que se hizo:

- La lista de conceptos con discrepancia se partió en dos por signo
  (`conceptos_tope_retuvo_de_menos` / `..._de_mas`). La nota de pluriempleo
  queda solo para la primera, y el texto arranca ahora "Que figure menos de
  lo esperado en ..." para que sirva igual cuando la línea trae un importe
  bajo y cuando directamente no figura (el `concepto_faltante` retiene 0, que
  también es de menos, y entraba a la misma lista diciendo "La diferencia
  en X" sobre algo que no estaba).
- Alerta nueva `tope_no_aplicado` para el caso contrario, y **solo cuando la
  app efectivamente topeó** (`base_remunerativa > tope_maximo`): ahí no hay
  nada que conjeturar, el tope es público y el exceso es una resta, así que
  se dice el hecho con los dos números. Es accionable frente al sindicato, a
  diferencia del "no se puede confirmar mirando un solo recibo" del otro
  caso. Si la app no topeó (sueldo por debajo del tope, o período sin tope
  cargado), el tope no explica nada y no se dice nada del tope: de ese caso
  ya avisa `tope_no_verificable`.
- Un mismo recibo puede caer en las dos listas (un aporte de menos y otro de
  más) y entonces salen las dos alertas, cada una nombrando solo a los suyos.
- Cuatro tests nuevos en `test_topes_base_imponible.py` (33 en total), uno de
  ellos con los números exactos del recibo que lo destapó. Los que ya estaban
  siguen pasando sin tocarse: el comportamiento solo cambia hacia el lado que
  no tenía ninguna prueba, que es por donde se coló.

Nota sobre el recibo que lo destapó, por si vuelve a aparecer en un golden
set: además **es incoherente consigo mismo**. Obra social (3%) y cuota
sindical (1,5%) salen de 4.615.388 = total 4.767.392 menos el refrigerio, que
es no remunerativo y cierra; pero jubilación y PAMI salen de 4.320.225, que
no es ninguna combinación de las once líneas del recibo (verificado por
fuerza bruta) ni ningún tope del catálogo — es el 93,6% de la otra base, un
factor sin explicación. El generador de esos PDF no vive en este repo.

## El flujo del recibo, encuadrado: cinco pantallas, un solo marco (2026-09-14)

Relevado por Sd mirando la app en escritorio: el recorrido del recibo eran
**cinco pantallas que no parecían de la misma app**. La primera (la guía de
foto) tenía la línea de pasos; "Tu recibo, listo" no la tenía y usaba los
botones redondeados viejos y un emoji de hoja como ícono; el cronómetro
tampoco la tenía; la de confirmar decía "2 de 3" sin línea; y la de resultado
no decía nada. Encima los paneles eran claros sobre el fondo claro de la app,
así que en una pantalla grande no se distinguía dónde empezaba el contenido.

La numeración además estaba mal, y no era un detalle de redacción: la
**lectura** era el paso 2 según la línea de la primera pantalla, pero la
pantalla de **confirmar** también decía "Paso 2 de 3". Un paso no puede ser
dos cosas.

Se armaron tres propuestas en `disenos/recibo-flujo-propuestas.html` (Marco /
Panel oscuro / Cáscara, con el conmutador de paleta de siempre) y Sd eligió
**Marco**. Lo que quedó:

- **Cada momento es un `.rc-panel`**: tarjeta oscura con filo de acento y el
  contenido en una hoja clara insertada (`.rc-hoja`), acciones abajo sobre el
  oscuro (`.rc-acc`). El oscuro despega el panel del fondo; la hoja deja leer
  diecisiete conceptos con importes, que era el argumento contra hacerlo todo
  oscuro (propuesta B).
- **Los bloques de la hoja perdieron su caja**: adentro del marco cada borde
  era un marco más. Los separa un hairline (`.rc-hoja > * + *`), y por eso
  `renderPreview` escribe directo sobre `#preview-contenido`, que ES la hoja
  -- si envolviera, sus bloques dejarían de ser hijos directos y no habría
  separador.
- **Tres pasos: Subí · Revisá · Resultado**, con la línea (`.rc-pasos`) en los
  cinco momentos. **Las dos esperas dejaron de ser huérfanas**: cada
  cronómetro es el estado `curso` del paso al que lleva. Así la lectura y la
  confirmación dejan de pelearse por el número 2.
- **"Tu recibo, listo" desapareció como pantalla**: elegir el archivo es un
  estado del paso 1 (`estadoPaso1()`), con el archivo y "Leer recibo" en el
  mismo panel. `ver()` perdió `'listo'` y acepta `null` para no mostrar
  ninguna, que es lo que se usa mientras la IA trabaja.
- **Un solo marco, una sola implementación**: los dos momentos estáticos
  declaran su estado en el HTML con `data-pasos` y los dos que arma el JS
  usan `panelPaso()`; los dos caminos llaman a `pasosHTML()`. Si hubiera dos
  implementaciones, en tres cambios serían dos marcos distintos.
- **La carátula del recibo pasó de oscura a clara.** Era `.rc-oscura`; un
  bloque oscuro adentro de una hoja blanca adentro de un panel oscuro son
  tres niveles y no manda ninguno. Conserva el filo de acento, que es lo que
  la distingue del resto de la hoja.
- **El veredicto perdió su título** y lo dice el encabezado del panel ("Hay 3
  diferencias"), una sola vez. Adentro quedan el ícono de estado -- que es lo
  que le da el color -- y los hallazgos.
- **`.rc-acc .btn.sec`, no `.rc-panel .btn.sec`.** El secundario sobre el
  oscuro va en blanco, pero adentro de la hoja tiene que seguir siendo el de
  siempre: scopeado al panel entero, "Enviar a mi sindicato" quedaba blanco
  sobre blanco.
- Quedó sin uso y se borró: `.rc-oscura`, `.rc-oscura-tit`, `.ia-leyenda`,
  `.ia-sub` (la leyenda y la bajada de la espera son ahora el título y la
  bajada del panel) y `.archivo`/`.thumb`, que eran de la pantalla que dejó
  de existir.

**Nada de la lógica cambió**: mismos endpoints, mismos datos, mismo
`renderPreview`/`renderResultado` salvo por dónde escriben. La verificación
se hizo renderizando la plantilla con Jinja a un archivo y recorriendo los
cinco momentos en el navegador.

## El recibo ajeno se leía entero antes de frenarse (2026-09-14)

Reportado por Sd: con sesión de un CUIL, subió el recibo de otro. "Leyó todo
y me mostró. Debió fallar antes."

El control existía y funcionaba -- pero en el lugar equivocado del recorrido.
`cuil_no_coincide()` se evaluaba en `/api/validar`, o sea al **confirmar**.
Para entonces `/api/leer` ya había devuelto el recibo completo y la pantalla
de confirmar le había mostrado a quien subió el archivo el nombre, el CUIL,
el empleador y todos los importes de otra persona. El bloqueo llegaba después
de lo único que había que evitar.

El CUIL del recibo recién se conoce **después** de leerlo (está en la
imagen), así que la llamada a la IA no se puede ahorrar y su costo se
registra igual -- si no, el panel de costos dejaría de decir el gasto real.
Lo que no sale de la ruta es el contenido: `/api/leer` corta con
**E-RECIBO-04** apenas compara, y lo hace **antes** de `registrar_recibo_
sospechoso`, porque de un recibo que no es de quien lo sube no se guarda
nada, ni el archivo.

**El mismo agujero estaba en el gemelo, y ahí era peor.** `/api/aportes` lee
el comprobante de ARCA, que también trae CUIL, y nunca lo comparaba: el
comprobante de otra persona no solo se mostraba, se **guardaba como semáforo
propio** (`guardar_semaforo` indexa por el CUIL de la sesión, no por el del
comprobante) y seguía ahí al volver a entrar. Corta con **E-APORTE-03**.

Detalles que valen para la próxima:

- **El chequeo de `/api/validar` NO se sacó.** Esa ruta se puede llamar sola,
  con cualquier payload: el corte de `/api/leer` protege a la persona que usa
  la app, el de `/api/validar` protege al catálogo y al historial de quien
  arma el POST a mano. Son dos cosas distintas.
- **Una sola regla de comparación**: `validador.cuiles_distintos()`, que
  `cuil_no_coincide()` ahora usa por dentro. El comprobante de ARCA trae el
  CUIL suelto y el recibo lo trae adentro de `empleado`; con dos
  implementaciones, en algún momento una de las dos normaliza distinto.
- **Ninguno de los dos afirma nada con datos incompletos**: si el CUIL del
  documento no se pudo leer, o no hay CUIL en la sesión, no se bloquea. Un
  bloqueo por un dato ausente es peor que el caso que evita.
- **Los dos mensajes tienen prohibido hablar de la foto.** El documento se
  leyó perfecto; el problema es de quién es (ver la regla en `errores.py`).
- Tests: `test_cuil_leer_ajeno.py` (9), incluido uno que revisa que **ni un
  dato del recibo ajeno aparezca en el cuerpo de la respuesta**, no solo que
  el status sea 403.

## Empleadores (CRUD, login propio, notificaciones y trámites externos)
Cuarto actor de la plataforma. Se construyó en rama `empleadores` (6 fases,
un commit por fase) y está mergeada a `main`. Hasta ahora el empleador era
solo un dato suelto (`Concepto.cuit_empleador`, `Trabajador.cuit_empleador`);
esta rama le dio identidad propia: CRUD desde `/admin`, login/autorregistro
propio, mensajería sindicato→empresa y formularios/trámites "externos" —
completamente separados de los sistemas homólogos del trabajador
(aislamiento total, mismo criterio que ya usa el resto de la plataforma
entre sindicatos).

- **Identidad en dos niveles**, mismo patrón que
  `CuentaTrabajador`/`Trabajador`: `CuentaEmpleador` (CUIT + clave, global,
  funciona en cualquier sindicato) + `Empleador` (fila por sindicato: Cuit,
  Razón Social, Domicilio, Teléfono, Provincia, Mail, `activo`,
  `registrado`). Un mismo CUIT puede estar dado de alta en varios
  sindicatos (multisindicato), igual que un CUIL en pluriempleo.
- **Módulo `"empleadores"`** en `modulos.py` (en `MODULOS`, NO en
  `MODULOS_INICIALES` — opt-in, ningún sindicato lo trae tildado por
  default) gatea TODO lo de esta sección: CRUD, notificaciones y trámites
  externos juntos, un solo interruptor.
- **CRUD** (`/admin` → pestaña "Empleadores" → sub-tab "Empresas"): alta/
  edición/baja lógica, aislado por sindicato como el resto del panel. Botón
  "Importar CUITs de conceptos" (`db.importar_cuits_de_conceptos`, también
  corrido una vez como migración de grandfathering al desplegar) crea
  filas `Empleador` mínimas a partir de los CUIT que ya aparecen en
  `Concepto.cuit_empleador` de ese sindicato — idempotente, reutilizable
  cuando aparecen CUIT nuevos más adelante.
- **Login: autorregistro**, igual que el trabajador — `/ingresar-empresa`,
  CUIT + clave propia la primera vez. El CUIT tiene que existir ya como
  `Empleador` activo en al menos un sindicato (mismo gate que
  `trabajador_registro` contra `Trabajador`). Cookies propias
  (`sesion_empleador`, `cuit_emp`, `sind_elegido_emp` — nombres
  deliberadamente distintos de los del trabajador, mismo motivo que
  "Cookie de sesión separada por rol": las dos sesiones tienen que convivir
  sin pisarse en el mismo navegador). Con el CUIT en varios sindicatos,
  `elegir_sindicato_empresa.html` deja elegir; con uno solo, entra directo.
- **App del empleador: `/empresa/inicio` (portada con tarjetas) +
  `/empresa` (tabbar de 2 pestañas, Notificaciones y Trámites)** — mismo
  patrón de dos capas que admin/trabajador (`/admin/inicio` + `/admin`,
  `/app/inicio` + `/app`). Al principio de esta rama `/empresa` era la
  única pantalla ("con solo 2 funcionalidades no hace falta esa capa
  extra"); se agregó la portada después, ver "Portada de /empresa..." más
  abajo, para el círculo de perfil y el formato de tarjetas.
- **Notificaciones a empleadores**: tablas propias
  (`NotificacionEmpleador`/`NotificacionEmpleadorDestinatario`), mismas
  columnas y mismo flujo preview→confirmar→enviar que ya existe para
  trabajador, pero **completamente separadas** — nunca comparten fila con
  las notificaciones al trabajador, ni siquiera cuando el mismo número de
  identidad es CUIL de un trabajador y CUIT de un empleador a la vez
  (verificado con test explícito). Criterios de destinatarios: CUIT
  puntual, "todos los empleadores activos", o por provincia — sin
  seccional ni cuit_empleador (no aplican del lado empleador). UI del lado
  admin en la sub-tab "Notificaciones" de "Empleadores"; del lado
  empleador, la pestaña Notificaciones de `/empresa` es directamente la
  lista con acordeón (sin modal, a diferencia del trabajador — acá la
  pestaña ya es el contenido).
- **Trámites externos**: mirror completo del sistema de Trámites del
  trabajador sobre 6 tablas propias (`TipoTramiteEmpleador`,
  `CampoTramiteEmpleador`, `TramiteEmpleador`, `RespuestaTramiteEmpleador`,
  `NotaTramiteEmpleador`, `TramiteEmpleadorLog`) — mismos tipos de campo,
  mismo ancho completo/mitad/tercio, mismo constructor con arrastrar para
  reordenar y vista previa en vivo, misma numeración de expediente con
  reintento ante colisión, mismos 5 estados (`iniciado → en_tratamiento →
  respondido → espera_info → terminado`, con `terminado` bloqueando
  cambios de cualquier lado). El constructor vive en `/admin` →
  "Empleadores" → sub-tab "Trámites", con sus propios 2 sub-sub-tabs ("Ver
  trámites"/"Crear formularios", namespace `.emptram-subtab`/
  `cambiarSubEmpresaTramite`, SIN compartir funciones ni listeners con el
  constructor de trabajador). Cambiar el estado o agregar una nota **desde
  el admin** dispara automáticamente una notificación al empleador (mismo
  criterio que `_notificar_cambio_tramite` para trabajador); una nota de la
  empresa NO se autonotifica.
  - **Tratamiento visual "más intenso" a propósito**: tanto la vista
    previa del constructor en admin como el formulario real en
    `/empresa` usan clases propias (`.tramx-*`, no `.campo-tram`/
    `.tram-input` que usa trabajador) con el fondo casi blanco
    reemplazado por un `color-mix` con `--marca-primario` — se nota la
    diferencia de un vistazo entre un trámite de trabajador y uno de
    empresa, sin salirse de la paleta de marca del sindicato.
- **Constantes reusadas sin duplicar**: `ESTADOS_TRAMITE`/
  `ESTADOS_TRAMITE_LABEL` (db.py) y `TIPOS_DATO_TRAMITE`/
  `ANCHOS_CAMPO_TRAMITE`/`ARCHIVO_MIMES_TRAMITE`/`_campos_tramite_validos`/
  `_leer_archivo_tramite` (main.py) son datos/validación sin estado propio
  de ningún rol — la duplicación deliberada de esta rama es de tablas y
  rutas, no de esas constantes.
- **Rutas bajo prefijo `/empresa`/`/api/empresa`** (no sufijo) — `_panel_de`/
  `_rol_de` (main.py) resuelven el login correcto por prefijo de path para
  los manejadores de excepción; si las rutas de API fueran sufijo,
  caerían en la rama genérica `/api` → rol "trabajador" y un 403 de
  empleador redirigiría al login equivocado.
- **Datos de prueba** (`cargar_demo.py`): UOM tiene 2 empleadores
  ("Constructora Ejemplo SA" CUIT 30111222339, "Metalúrgica del Sur SRL"
  CUIT 30999888776); Gastronómica tiene el mismo CUIT 30111222339
  ("Constructora Ejemplo SA") — mismo criterio que el CUIL de pluriempleo
  27222222224, para poder probar el selector multisindicato del lado
  empleador de una. El script NO precrea `CuentaEmpleador` (el
  autorregistro es el flujo real) — solo imprime el CUIT a usar en
  `/ingresar-empresa`. Los 2 sindicatos de demo traen el módulo
  `"empleadores"` habilitado de una.

## Portada de /empresa, perfil del empleador y globos propagados (2026-08-18)
Construido directo en `main` sin plan formal, sobre la rama `empleadores`
ya mergeada.

- **`/empresa/inicio`** (`templates/empresa_portada.html`, nueva) — mismo
  patrón de portada con tarjetas que ya usan `/admin/inicio` y `/app/inicio`
  (reusa `static/marca.css`: `.enc`/`.pad`/`.hola`/`.tarjetas .acceso`/
  `.acceso-badge-wrap`/`.badge-noleidas`/`.circulo-acento`/`.overlay`/
  `.btn-flotante`, en vez de reinventar CSS como hace `empresa.html`, que
  es standalone). Login/registro/`elegir`/`cambiar` del empleador ahora
  redirigen acá (antes iban directo a `/empresa`, que sigue existiendo sin
  cambios como la pantalla funcional con las 2 pestañas de siempre --
  mismo criterio que `/admin/inicio` → `/admin`). Tarjetas: Notificaciones
  (con `badge-noleidas` = no leídas) y Trámites -- ambas siempre visibles,
  no hay gating por módulo propio del lado empleador (ya está gateado por
  tener `empleadores` habilitado en el sindicato, condición para que
  exista la fila `Empleador` en primer lugar). `empresa.html` suma
  `abrirDesdeHash()` (mismo patrón que `admin.html`) para que las tarjetas
  salten directo a la pestaña `#notificaciones`/`#tramites`, más un botón
  flotante "Inicio" (`.btn-home`, `right:68px`) al lado del "Salir" que ya
  existía.
- **Perfil del empleador editable, con foto** -- mirror exacto de "Perfil
  del trabajador" (ver esa sección más abajo), adaptado a los campos que
  ya tiene `Empleador` (razón social, domicilio como campo único --no
  separado en calle/número/piso como `Trabajador`--, provincia, teléfono,
  mail; el CUIT nunca se toca). Foto en `CuentaEmpleador.foto_datos`/
  `foto_mime` (migración `bd0236c61d6c`) -- una sola por CUIT, no por
  sindicato, mismo criterio que `CuentaTrabajador.foto_datos`. Rutas
  `POST /api/empresa/perfil`, `POST /api/empresa/perfil/foto`,
  `GET /perfil-empleador-foto/{cuit}` (auth: sesión de empleador Y que el
  CUIT de la sesión coincida con el de la URL, igual que el trabajador).
  El redimensionado a baja resolución (160×160 JPEG) lo hace el cliente
  con el mismo `redimensionarFotoPerfil()` copiado tal cual.
- **Globos de notificaciones, propagados por la rama** -- hasta ahora el
  globo de "Ver trámites" (trabajador y empleadores) solo vivía en la
  sub-pestaña más profunda de `/admin`; no llegaba ni a la pestaña
  principal del nav-strip ni a la tarjeta de la portada. Ahora se propaga
  en cadena, mismo número en los tres niveles:
  - Sub-pestaña "Ver trámites" (ya existía).
  - `tab-btn` del nav-strip en `/admin` (`data-panel="tramites"` y
    `data-panel="empleadores"`, nuevo) -- ambos con `position:relative`
    inline para anclar el `badge-noleidas` como hijo directo, mismo truco
    que ya usaba la sub-pestaña.
  - Tarjeta de `/admin/inicio` (la de Trámites ya lo tenía; la de
    Empleadores lo suma ahora, con `tramites_empresa_nuevos` agregado al
    contexto de `admin_inicio()`).
  El polling en vivo (cada 30s, ya existía) ahora actualiza los tres
  lugares con una sola función helper (`_actualizarBadgeEn(selector,
  idBadge, cantidad)`) en vez de tener la lógica de crear/actualizar/sacar
  el `<span>` repetida -- **ojo**: el globo de la tarjeta de portada NO
  tiene este polling (es una pantalla server-side aparte, sin JS de
  actualización en vivo, mismo criterio que el resto de esa pantalla). Del
  lado empleador, el nivel más alto es la tarjeta "Notificaciones" de
  `/empresa/inicio` -- no hace falta propagar más porque ahí ya está el
  número agregado de no leídas.

## Ajustes de recibos, aportes y trámites (2026-08-18)
Tres cambios chicos, construidos directo en `main` sin plan formal.

- **Recibos reportados también cuentan como afiliado cotizante**: antes,
  al padrón/listado de "Afiliados cotizantes" (`EnvioSindicato`, ver art.
  21 bis Dto 407/2026) solo llegaban los recibos SIN discrepancias
  (enviados con el botón "Enviar a mi sindicato",
  `POST /api/enviar-sindicato`) -- un recibo reportado con inconsistencias
  (`POST /api/reportar`) solo quedaba en "Reportes", nunca en el padrón,
  aunque el descuento de cuota sindical se haya hecho igual. Ahora
  `api_reportar` (main.py), además del `Reporte` de siempre (para que el
  sindicato lo revise), registra TAMBIÉN un `EnvioSindicato` -- mismo
  padrón, no lo reemplaza -- y marca `ReciboVerificado.enviado_sindicato`,
  igual que ya hacía el envío sin discrepancias.
- **Estado "INFORMADO" del comprobante de aportes de ARCA**: además de
  pagado/parcial/impago/no_presentada/no_declarado, algunos comprobantes
  muestran "INFORMADO" -- el aporte está en regla pero se hizo a una Caja
  previsional u organismo provincial en vez de ARCA directamente (pasa con
  empleados públicos de la Provincia de Buenos Aires, caso real
  reportado). No es un estado nuevo del semáforo: `ESQUEMA_APORTES`
  (extractor.py) le aclara a la IA que "INFORMADO" mapea a "pagado"
  (semáforo verde) y "NO INFORMADO" a "impago" (rojo) -- sin tocar
  `semaforo.py`.
- **Trámites: popup para elegir estado después de responder** (2026-08-18,
  luego reemplazado por el chat estilo WhatsApp del 2026-08-19, ver más
  abajo -- se deja documentado por el bug de z-index que enseñó, útil para
  cualquier overlay/modal futuro): mandar una nota nunca cambió el estado
  del trámite por sí solo -- pero como responder suele implicar avanzarlo,
  se agregó un popup (`#overlay-estado-tramite`) justo después de enviar
  la nota, con el estado actual preseleccionado. **Ojo con dónde vive en
  el HTML**: tiene que estar FUERA de `.app-bar-fija` (position:sticky +
  z-index:21) -- un z-index más alto puesto en un descendiente de ese
  contenedor queda atrapado comparándose solo contra otros descendientes
  de `.app-bar-fija`, así que nunca le gana en pantalla a un modal que
  vive afuera. Se descubrió armando esta misma feature: el popup quedaba
  tapado detrás del modal de detalle de trámite.

## Chat de Trámites estilo WhatsApp (2026-08-19)
Rediseño visual de las 4 pantallas que muestran el detalle de un trámite
(trabajador.html, empresa.html, y las dos ramas del modal de admin.html) --
reemplaza la lista de "Notas" + el "Historial" aparte (mostraban casi la
misma información dos veces, el segundo era prácticamente un eco del
primero) por un solo hilo cronológico tipo chat: mensajes propios a la
derecha, de la contraparte a la izquierda, avatar chico (foto de perfil o
logo del sindicato) para identificar de un vistazo, texto recortado a 2
líneas + ícono de clip si hay adjunto. Los cambios de estado (`log`,
filtrado a solo `creado`/`cambio_estado` -- las entradas `nota_admin`/
`nota_trabajador`/`nota_empresa` se descartan porque ya se ven como
burbujas) quedan como píldoras de sistema centradas, intercaladas en el
mismo hilo por fecha.

- **Un solo modal para leer + responder + cambiar estado**: clickear
  cualquier burbuja (o el botón "Responder"/"Responder o cambiar estado…"
  al pie del chat cuando no hay nada para clickear todavía) abre un modal
  con el mensaje completo, la caja de respuesta, y -- solo del lado admin
  -- el selector de Estado + "Actualizar estado", todo junto. Esto
  **reemplazó** el popup "¿Este trámite cambia de estado?" del punto
  anterior: ya no hace falta, la decisión de estado vive en el mismo lugar
  que la respuesta en vez de en un paso aparte.
- **Avatar por foto de perfil**: trabajador.html usa `/perfil-foto/{cuil}`
  (la propia, si `tiene_foto_perfil`) para sus propios mensajes y el logo
  del sindicato (`/logo/{id}`, ya público) para los del sindicato; mismo
  criterio invertido en empresa.html con `/perfil-empleador-foto/{cuit}`.
  admin.html necesita ver la foto de la CONTRAPARTE (trabajador o
  empleador), que antes solo la veía su propio dueño -- `GET /perfil-foto/
  {cuil}` y `GET /perfil-empleador-foto/{cuit}` (main.py) ahora ADEMÁS
  autorizan al admin de un sindicato donde ese CUIL/CUIT esté empadronado/
  dado de alta (mismo criterio que ya usa `_autorizado_para_tramite` para
  los adjuntos). Sin foto (403/404 o una imagen no decodificable), el
  `<img onerror="...">` cae a un ícono/iniciales de respaldo -- no hace
  falta un flag "tiene_foto" por mensaje, el fallback es puramente client-
  side.
- **Bug real encontrado y corregido armando esto**: las funciones
  `async function` declaradas DENTRO de un bloque `if (...) { }` (como el
  `if (document.getElementById('tp-tramites')) {...}` que envuelve todo el
  JS de Trámites en trabajador.html/empresa.html) NO se filtran al scope
  global por semántica Annex B del motor de JS -- a diferencia de las
  `function` comunes, que sí lo hacen. Como el formulario de respuesta usa
  `onsubmit="return enviarNotaTramiteTrab(event)"` (un atributo HTML
  inline, que resuelve el nombre contra `window`), la función no se
  encontraba y el formulario hacía un submit real de página completa en
  vez de llamarla. Se corrigió asignando explícitamente
  `window.enviarNotaTramiteTrab = async function (ev) {...}` -- mismo
  patrón que el código ya usaba para `window.abrirTramiteDetalleTrab`.
  Las funciones sync (`abrirMensajeTramiteTrab`, etc.) no tienen este
  problema, sólo las `async`.

## Piloto de RAG sobre el convenio (2026-08-23)

Rama `rag-convenio`, 4 bloques. Plan en `PLAN_RAG_CONVENIO.md`, medición en
`medicion_rag/`. Objetivo declarado: **aprender el patrón RAG** en algo de
bajo riesgo antes de aplicarlo a algo crítico.

### Lo que se midió ANTES de escribir código

La dimensión del vector queda fijada en la columna y cambiarla es migración
más reindexado completo, así que el modelo se eligió con evidencia. Se midió
con el convenio real de AEFIP (74 páginas, 174 artículos) y 18 preguntas —
16 con artículo esperado y 2 que el convenio NO contesta:

| Modelo | dim | recall@8 | margen |
|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 384 | 76% | -0,029 |
| paraphrase-multilingual-mpnet-base-v2 | 768 | 47% | -0,106 |
| **intfloat/multilingual-e5-large** | **1024** | **94%** | **+0,011** |

**mpnet perdió siendo el doble de grande que MiniLM.** No es tamaño, es
familia: los `paraphrase-*` son de similitud SIMÉTRICA y RAG es asimétrico
(pregunta corta contra párrafo largo). Regla para el futuro: elegir por
familia antes que por dimensión.

### El hallazgo central: la baranda no puede ser un número

El margen de e5 es positivo pero de 0,011. La pregunta *"¿cómo se afecta mi
SIPES si tengo inasistencias?"* — que el convenio no contesta — puntúa 0,816
y recupera los artículos 63 y 64, porque la pregunta ES sobre inasistencias.
La peor pregunta legítima puntúa 0,826.

**Los vectores no distinguen "habla del tema" de "contesta la pregunta"**:
esa diferencia es semántica, no geométrica. Así que el umbral quedó como
filtro barato para lo evidente (Puerto Madero, 0,766) y la baranda real vive
en el prompt, con el caso de las inasistencias escrito como ejemplo. Por lo
mismo RAG usa `claude-opus-5`: acá el juicio del modelo ES la baranda.

En el test de aceptación el sistema rechazó las dos negativas, incluida la
difícil. 8 de 8.

### Lo que el convenio real enseñó sobre el troceo

Ninguno de los tres se hubiera visto con un documento de juguete:

1. **Las notas de acta fuera del texto vectorizado.** Son ~116 con redacción
   casi idéntica: adentro hacían que el 60% de los artículos se parecieran
   por su boilerplate en vez de por su contenido.
2. **Los encabezados de sección van al fragmento SIGUIENTE.** Están escritos
   antes del marcador del artículo al que pertenecen. Caso real: "6)
   INDEMNIZACIÓN ESPECIAL POR JUBILACIÓN" quedaba al final del artículo 23,
   que habla de guarderías — y la búsqueda de jubilación traía ese.
3. **Sub-trocear los artículos largos.** Van de 67 a 11.812 caracteres; los
   29 que superaban el límite del modelo se truncaban EN SILENCIO.

### Bugs encontrados al probar, y su causa real

- **Un documento podía quedar en "procesando" para siempre.** Apareció al
  cortarse el proceso a mitad de un reindexado. El manejo de excepciones no
  cubre esto: no hay excepción, hay muerte del proceso — y en Render pasa con
  CADA deploy que ocurra mientras alguien indexa. El arreglo aprovecha una
  certeza: la indexación corre en un hilo de ESE proceso, así que ninguna
  sobrevive a un reinicio; al arrancar, todo lo que esté en "procesando"
  está muerto por definición.
- **Memoria al indexar.** Embeber 246 fragmentos de una sola vez pide ~1 GB
  en un array y tumba el proceso. De ahí los lotes de 8. **El pico al
  INDEXAR supera al del modelo en reposo**: la instancia se dimensiona por la
  carga, no por la consulta.
- **"TITULO IESTATUTO".** La extracción pega el número romano con el nombre
  de la sección; esa cadena entraba al texto vectorizado como token basura.
- **"De dónde sale" mentía.** El pie listaba los 8 fragmentos que se le
  pasaron al modelo, no los que citó. Se filtra por número de artículo
  presente en la respuesta — justo la parte que tiene que dar confianza.

### Números para dimensionar

| | |
|---|---|
| Indexar un convenio de 74 páginas | ~9 min 15 s (247 fragmentos) |
| Carga del modelo, ya descargado | 3,3 s |
| Modelo en disco / RAM | 2,1 GB |
| Una consulta del trabajador | 88 ms + la llamada al modelo |

Para desplegar en Render hace falta **4 GB de RAM** y **pre-descargar el
modelo en el Build Command** — el filesystem es efímero y bajar 2,1 GB en el
primer request deja el servicio colgado ~75 s después de cada deploy.

### Lo que quedó afuera y por qué

- **Índice HNSW**: con pocos miles de fragmentos el escaneo secuencial gana,
  y uno construido sobre tabla vacía hay que reconstruirlo igual.
- **Gobernar la indexación desde plataforma** (ejecutarla fuera de horario
  pico o agendada), para que los 9 minutos de CPU no degraden la app. Idea
  acordada, sin implementar.
- **El sub-troceo parte las tablas.** Lo detectó el propio modelo al
  responder sobre el adicional técnico: avisó que su fragmento del cuadro de
  porcentajes estaba cortado. No rompe nada — avisa honestamente — pero es el
  próximo lugar donde mirar para mejorar calidad.

## Noticias (sindicato → trabajador)
Reemplaza el placeholder "próximamente" de Novedades. Modelo `Noticia`
(db.py): título, bajada, texto completo (URLs se auto-enlazan al mostrarse,
`main.py::_texto_con_links`), vigencia por fecha_desde/fecha_hasta (las dos
obligatorias — a diferencia de Formula, acá es un período cerrado), hasta 2
imágenes (bytes en la base, mismo patrón que el logo del sindicato). El
admin las carga desde `/admin` → pestaña Noticias. El trabajador las ve en
la portada (hasta 3, "Ver todas" → `/app?tab=novedades`, deep-link por query
param) y en la pestaña Novedades (lista completa); un click abre un overlay
con el detalle completo vía `GET /api/noticia/{id}` (aísla por sindicato
activo).

## Beneficios (sindicato → trabajador)
Carrusel de descuentos en la portada, mismo patrón de datos que Noticias.
Modelo `Beneficio` (db.py): rubro (título corto que se superpone a la
imagen), descripción (URLs se auto-enlazan igual que en Noticias), link
opcional, vigencia por fecha_desde/fecha_hasta (las dos obligatorias, período
cerrado), una sola imagen (a diferencia de Noticia que admite 2 — acá es la
que se expone en el carrusel). El admin lo carga desde `/admin` → pestaña
Beneficios. El trabajador ve los vigentes como carrusel en la portada
(`.carrusel-wrap`/`.carrusel-track` en `static/marca.css`): track flex con
`transform: translateX(...)` y transición CSS (desliza, no crossfade),
avanza solo cada 5s, con flechas manuales a los costados si hay más de uno
vigente; el alto está topeado a 88px (igual que las tarjetas de acceso)
porque es secundario, el ancho está topeado a 480px y centrado (si no, en
desktop se estira a lo ancho de toda la pantalla y queda muy chato). Las
imágenes usan `object-fit: contain` (se ven enteras, con relleno `--sup-2`
a los costados si no calzan) en vez de `cover` (recortaba). Un click abre
un overlay con el detalle completo vía `GET /api/beneficio/{id}` (aísla por
sindicato activo, mismo criterio que noticias).

## Seccionales del sindicato
Modelo `Seccional` (db.py): sindicato_id, nombre, dirección. CRUD simple en
`/admin` → pestaña Seccionales (sin vigencia, sin imágenes — es solo un dato
descriptivo). `Trabajador.seccional_id` (FK opcional, nullable): se elige de
un `<select>` en el alta/edición manual de trabajador; NO está en el alta
masiva. Borrar una seccional no está bloqueado por tener trabajadores
asignados — los deja con `seccional_id = NULL` (`borrar_seccional` en
main.py nullifica antes de borrar). No afecta validación de recibos.

**Destino por seccional en Noticias y Beneficios**: ambos modelos tienen
`destino_seccionales` (JSON, lista de `Seccional.id`). Lista vacía (default)
= todas las seccionales, incluidos los trabajadores sin seccional asignada;
si no está vacía, SOLO la ven los trabajadores con esa(s) seccional(es) —
uno sin seccional no ve contenido dirigido. El form de alta/edición en
`/admin` muestra un grupo de checkboxes (uno por seccional del sindicato,
`.check-seccionales` en el `<style>` de admin.html) solo si el sindicato
tiene seccionales cargadas; sin marcar ninguna = todas. `db.visible_para_seccional()`
es el filtro; `db.noticias_vigentes()`/`db.beneficios_vigentes()` ahora
piden `seccional_id` (la del trabajador, resuelta con
`db.seccional_de_trabajador(cuil, sindicato_id)`). El admin puede targetear
solo seccionales de SU sindicato — `main._destinos_validos()` descarta las
ajenas o inventadas en silencio, mismo criterio que `seccional_id` del alta
de trabajador.

## Administradores del sindicato (self-service, 2026-08-16)
Antes solo plataforma podía dar de alta o ver los `UsuarioSindicato` de un
sindicato (`POST /plataforma/usuario`, `GET /plataforma/admins/{id}`) — un
sindicato no tenía forma de listar ni sumar administradores propios sin
pedírselo a plataforma. Ahora `/admin` → pestaña "Administradores" (siempre
visible, no depende de ningún módulo, mismo criterio que Trabajadores y
Seccionales) permite, scopeado SIEMPRE al `sindicato_id` de la sesión (nunca
un campo del form): listar, dar de alta (con clave inicial —
`debe_cambiar_clave=True`, mismo patrón que ya usa plataforma), editar el
nombre, y activar/desactivar. Alcance elegido a propósito: **cambiarle la
clave a un administrador YA EXISTENTE sigue siendo solo vía plataforma** —
no se amplía ese flujo transitorio. Bloqueo real: `admin_usuario_baja` no
deja desactivar al último administrador activo del sindicato (si no, un
sindicato podría quedarse sin nadie que pueda entrar a `/admin`, y solo
plataforma podría reactivarlo a mano).

## Confirmar concepto pendiente de revisión
`Concepto.pendiente_revision` ya se limpiaba como efecto secundario de
editar y guardar un concepto (no era evidente en la UI). Ahora también hay
un botón "Confirmar" dedicado (`POST /admin/concepto/confirmar`) que solo
saca la marca, sin tocar los demás datos del concepto.

## Alerta de posible adulteración en recibos
La IA que lee el recibo (`extractor.extraer()`) también evalúa, con alto
grado de certeza únicamente, si hay señales de edición/adulteración en 4
lugares puntuales: los totales, el CUIL del trabajador, el CUIT del
empleador y cualquier fecha — NO revisa el resto del recibo. Devuelve
`alerta_adulteracion: {"detectada": bool, "motivo": str|null}` en el JSON.
Si `detectada` es true, `/api/leer` (main.py) **no bloquea el proceso** —
el trabajador sigue normalmente — pero: (1) devuelve la alerta en la
respuesta para que `trabajador.html` muestre un aviso no bloqueante
("Algunos datos podrían estar alterados...", reusa `.alerta-legal`) y (2)
guarda el archivo original (imagen o PDF, bytes en la base, mismo patrón
que el logo del sindicato) en la tabla nueva `ReciboSospechoso` —
`db.registrar_recibo_sospechoso()`. Es a modo de prueba: el trabajador
todavía NO puede enviarlo al sindicato desde acá (queda para una etapa
siguiente, por su propia voluntad). Solo el admin de **plataforma** (no el
del sindicato) puede ver esos archivos, en una pestaña nueva "Recibos con
alerta" en `/plataforma` — listado (`db.recibos_sospechosos_listado()`) +
`GET /plataforma/recibos-sospechosos/{id}/archivo` para abrir el archivo
(chequea `rol == "plataforma"`, 403 para cualquier otro). El control NO
aplica al comprobante de aportes de ARCA (`extraer_aportes()`), a
propósito: es una captura de un sitio oficial, no un documento que la
empresa emite y podría alterar.

## Detalle de recibo en modal (no inline)
Los 3 listados que mostraban el detalle de un recibo expandiendo una fila
DEBAJO en la misma tabla (poco práctico) ahora abren un modal centrado:
encabezado con fondo `var(--marca-base)` y el título, cuerpo blanco con el
detalle en una tarjeta levemente destacada (`#faf9f6` en admin.html,
`var(--papel)` en trabajador.html). Afecta:
- `admin.html` → Reportes (`verReporte`) y Afiliados cotizantes (`verEnvio`):
  el HTML del detalle se sigue renderizando server-side en una `<tr>` oculta
  (igual que antes), pero ahora un componente `#modal-recibo-overlay`
  compartido copia su `innerHTML` al abrir en vez de mostrar esa fila.
- `trabajador.html` → "Ver mis recibos verificados" (`toggleHistorialItem`):
  el detalle se arma client-side igual que antes (`renderHistorialDetalle`),
  pero se inyecta en el mismo tipo de modal en vez de expandir un `<div>`
  bajo la fila.

**Bug real encontrado y corregido**: los botones "Ver" de Reportes/Afiliados
cotizantes pasan `{{ r.cuil|tojson }}`/`{{ r.periodo|tojson }}` como
argumentos al `onclick` -- `tojson` genera comillas dobles, y el atributo
`onclick="..."` también usaba comillas dobles, así que el HTML se cortaba en
la primera comilla del cuil (`onclick="verReporte(1, "` truncado, resto
descartado). Mismo patrón que ya usan `editarNoticia`/`editarBeneficio` en
este archivo: cuando un `onclick` recibe un valor con `|tojson`, el atributo
tiene que ir con comillas simples (`onclick='...'`).

## Perfil del trabajador (editable, con foto -- 2026-08-17)
El modal "Tu perfil" (portada.html, botón `.circulo-acento`) pasó de ser
solo lectura a editable, y pasó del `.modal-hoja` oscuro compartido (con
noticia/beneficio/acerca) al mismo criterio claro+encabezado de marca que
ya usa Notificaciones -- reusa directamente sus clases (`.modal-notif-caja`/
`.modal-notif-enc`/`.modal-cerrar-clara`), no se duplicó CSS.

- **Qué se edita**: todo menos el CUIL (identidad, no se toca). Nombre,
  domicilio (calle/número/piso), localidad (ciudad/provincia -- mismo
  `db.PROVINCIAS_AR` que ya usa el alta de trabajador en `/admin`),
  teléfono, mail. `POST /api/perfil` → `db.actualizar_perfil_trabajador`.
  **Ojo con el alcance**: `Trabajador` es por sindicato (pluriempleo), así
  que esto edita el empadronamiento del sindicato ACTIVO nada más -- no
  existe un domicilio único de la persona en este modelo, no se tocó esa
  arquitectura para esta feature.
- **Foto de perfil**: una sola por CUIL (no por sindicato -- se ve igual
  sin importar qué sindicato esté activo), vive en
  `CuentaTrabajador.foto_datos`/`foto_mime` (la identidad global, no
  `Trabajador`). El achicado a **muy baja resolución** lo hace el
  CLIENTE antes de subir: `redimensionarFotoPerfil()` dibuja la imagen en
  un `<canvas>` recortada a cuadrado (cover, centrado) y la exporta a JPEG
  160×160 calidad .75 (unos pocos KB) -- el servidor (`POST
  /api/perfil/foto`) solo valida tipo (jpeg/png/webp) y tamaño (tope 1 MB,
  de sobra), no reprocesa la imagen de nuevo. `GET /perfil-foto/{cuil}` la
  sirve -- no es pública como el logo del sindicato, exige sesión de
  trabajador Y que el CUIL de la sesión coincida con el de la URL (403
  para cualquier otro, ver test_perfil_trabajador.py).
- **Círculo de la portada** (`.circulo-acento`, arriba a la derecha de
  "Hola, {nombre}"): muestra la foto si existe (`tiene_foto_perfil`,
  calculado server-side), si no el ícono de silueta de siempre -- sin
  cambios de comportamiento para quien no cargó foto.
- **Tamaño y borde (2026-08-17)**: los dos círculos (`.circulo-acento` en
  la portada y `.perfil-foto-circulo` dentro del modal) se agrandaron un
  20% (34px→41px y 84px→101px) y suman un borde de 2px color acento de la
  marca del sindicato (antes `.circulo-acento` no tenía borde propio --
  el fondo ya era del mismo acento así que no se notaba sin foto -- y el
  del modal usaba `var(--linea)`, un gris neutro). Con una foto cargada,
  el borde enmarca la imagen; sin foto, se sigue viendo igual que antes
  (mismo color que el fondo/silueta).
- **Lightbox al hacer clic en la foto DENTRO del modal**: `.overlay-foto-
  grande`, `max-width:25vw; max-height:25vh` -- tope explícito a un cuarto
  de pantalla, a propósito (pedido así): la foto ya es de muy baja
  resolución, no tiene sentido agrandarla más que eso.
- **Actualización en vivo sin recargar**: guardar el nombre actualiza
  "Hola, {primer_nombre}" en el momento (la respuesta de `/api/perfil` ya
  trae el nombre recalculado); subir una foto la muestra al instante con
  un blob URL local (más rápido que esperar el round-trip de volver a
  pedir `/perfil-foto/...`), que la seguridad de sesión de esa ruta no
  necesita para la propia sesión.

## Versionado — detalle
`version.py`: constantes `VERSION_TRABAJADOR`/`VERSION_ADMIN`/
`VERSION_PLATAFORMA` (arrancan las tres en "0.01.00") + `FECHA_VERSION`. Se
actualizan a mano en cada deploy — el número lo indica el usuario en el
prompt de cambio, no hay automatismo. La regla de incremento está en
CLAUDE.md, sección "Método de trabajo". Cada pantalla de inicio (portada,
`/admin`, `/plataforma`) tiene un link discreto "Acerca de" al pie que abre
un overlay mostrando la versión de ESA app puntual (no las tres) + fecha del
despliegue.

## Semáforo de aportes persistente
`Trabajador.semaforo_datos`/`semaforo_actualizado` (JSON) guardan el último
resultado de `calcular_semaforo()`. `POST /api/aportes` lo persiste;
`GET /app` lo pre-pinta con `semRender()` si existe (antes se perdía al
navegar o recargar — arrancaba siempre en blanco). "Actualizar con otra
captura" sigue disponible debajo del semáforo ya pintado.

## Uso de la API de IA (costo real)
`UsoIA` (db.py): una fila por cada llamada real a la API de Anthropic —
sindicato_id, cuil, tipo ("recibo" | "aportes" | "aprendizaje"), modelo,
tokens_entrada/tokens_salida (los que devuelve la propia respuesta,
`msg.usage`, no un estimado). Se registra en el mismo request que hace la
llamada (`extractor.extraer()`/`extraer_aportes()` devuelven `(datos, uso)`),
así el conteo no depende de que el trabajador confirme el recibo ni lo
reporte al sindicato — es el costo real, se use o no. Listado filtrable
(sindicato/modelo/tipo) en `/plataforma` → pestaña "Uso de IA". Guarda tokens
crudos, no un costo en $ (los precios de Anthropic cambian).

## Hallazgo pendiente, no arreglado
`db.cargar_seed_si_vacio()` sigue disparando el seed histórico de AEFIP
(`data/seed_aefip.json`) apenas la tabla `Concepto` está vacía, aunque
"Decisiones tomadas" (CLAUDE.md) dice que la demo arranca sin AEFIP. Se
nota al recrear la base local desde cero (`db.crear_tablas()` sin
`cargar_demo.py` corrido antes): aparece un sindicato "AEFIP" fantasma con
id=1, corriendo los ids de los sindicatos de demo. No afecta producción
real (nunca se recrea la base de Render desde cero), pero conviene
revisarlo antes de confiar en ids fijos en scripts de diagnóstico.

## Desarrollo local con Postgres — detalle (2026-08-16)
`docker-compose.yml` (raíz del repo) levanta un Postgres 16 en
`localhost:5432`, con usuario/base `mitrabajo`/`mitrabajo_dev` (credenciales
de desarrollo, sin ningún secreto real). Con `DATABASE_URL` descomentado en
`.env`, `db.py` detecta Postgres solo (misma lógica que ya elegía el motor
en producción, sin cambios de código) y el flujo local pasa a ser IDÉNTICO
al de producción: `alembic upgrade head` crea el esquema (no
`crear_tablas()`), después `cargar_demo.py` siembra los 2 sindicatos de
demo.

- **Bug real encontrado al hacer esto** (y la razón de por qué valió la
  pena el cambio): `db.py` nunca llamaba a `load_dotenv()` — solo lo hacía
  `auth.py`. Corriendo la app completa (`uvicorn main:app`) funcionaba por
  el orden de imports, pero `python -m alembic upgrade head` importa
  `db.py` directo desde `migrations/env.py`, sin pasar por nada que cargue
  el `.env` antes — así que `DATABASE_URL` quedaba vacío y Alembic corría
  contra SQLite en silencio. En Render nunca se notó porque ahí
  `DATABASE_URL` es una variable de entorno real, no un `.env`. Fix: `db.py`
  ahora llama a `load_dotenv()` él mismo, antes de leer `DATABASE_URL`.
- Ese fix por sí solo hubiera roto el aislamiento de los tests (con
  `DATABASE_URL` real en `.env`, cualquier `test_*.py` que hiciera
  `import db` habría terminado apuntando al Postgres de Docker en vez de
  su SQLite temporal). `conftest.py` (raíz del repo) fuerza
  `DATABASE_URL=""` ANTES de que pytest importe ningún `test_*.py` —
  un solo archivo nuevo en vez de tocar los ~40 existentes.
- SQLite sigue funcionando como fallback (sin Docker: comentar/borrar
  `DATABASE_URL` en `.env`) para quien no tenga Docker instalado, pero deja
  de ser el flujo recomendado.
- Los tests (`test_*.py`) **NO cambian de motor**: siguen usando SQLite en
  un archivo temporal por proceso (rápido, aislado, sin depender de que el
  contenedor esté corriendo) — el objetivo de este cambio es la paridad del
  *loop de desarrollo interactivo* con producción, no la suite de tests.
- Confirmado corriendo `alembic upgrade head` contra el Postgres de Docker
  desde cero (revisión `cbe17211376d` hasta la última): las 26 migraciones
  de la historia completa del proyecto aplican limpio.

## App del trabajador instalable (PWA) — 2026-08-24
Pedido explícito del usuario, evaluado antes de construir (bajo riesgo,
aditivo: manifest + íconos + JS de banner + un service worker mínimo, sin
tocar rutas ni lógica existente). Alcance a propósito acotado a la app del
**trabajador** (`/app/inicio` + `/app`, `scope` del manifest = `/app`) — no
toca `/admin`, `/plataforma` ni `/empresa`.

- **Ícono, Variante A**: hexágono central+derecho en línea blanca, hexágono
  izquierdo relleno color miel, sobre fondo azul oscuro (`#152238`) — mockup
  que pasó el usuario (dos variantes, A y B). Se previsualizaron ambas como
  ícono recortado a distintos tamaños reales (40-56px) antes de elegir: la
  B (las 3 solo con línea) perdía nitidez a tamaño chico, la A se mantenía
  legible. El usuario confirmó la A.
- **Generación de los PNG, sin librería de SVG disponible**: este entorno
  de desarrollo no tiene Node.js, cairosvg, rsvg-convert ni Inkscape
  instalados -- se generaron los 5 archivos (`static/icons/icon-192.png`,
  `icon-512.png`, `icon-512-maskable.png`, `apple-touch-icon.png` 180px,
  `favicon-64.png`) con un script Python de un solo uso (Pillow, ya
  instalado en el Python del sistema) que dibuja los mismos polígonos
  exactos del mockup aprobado -- NO una aproximación nueva, los mismos
  puntos que se usaron en la vista previa que el usuario vio y confirmó.
  El script vive solo en el scratchpad de la sesión, no en el repo (los
  PNG resultantes sí se commitean, son el artefacto final).
- **¿Por qué el ícono de Colm3na antes de terminar el rebranding
  completo?**: el usuario está en pleno rebranding a "Colm3na" pero el
  resto de la app (títulos, textos) todavía dice "Mi Trabajo" en todos
  lados. Se usó igual el ícono/nombre "Colm3na" en el manifest y en
  `apple-mobile-web-app-title` porque el usuario lo pidió explícitamente
  ("todavía estamos en un entorno controlado, sabemos qué teléfonos
  instalamos") -- transitorio, sabiendo que en Android el ícono se
  actualiza solo cuando esté el definitivo, pero en iPhone cada usuario que
  ya lo instaló va a tener que reinstalar a mano para ver el ícono nuevo
  (limitación real de "Agregar a pantalla de inicio" de Safari, sin
  solución del lado del servidor). Si en algún momento se define el ícono
  definitivo de Colm3na, hay que avisarle a los usuarios de iPhone que
  reinstalen -- no hay forma de forzarlo.
- **`manifest.json`** (`static/manifest.json`): `name`/`short_name`
  "Colm3na", `start_url` `/app/inicio` (la portada, entrada natural),
  `scope` `/app`, `display` `standalone`, `background_color`/`theme_color`
  fijos en `#152238` (el fondo del ícono) -- **no** toma el color de marca
  del sindicato activo, a propósito: es un solo ícono/nombre para toda la
  plataforma (decisión explícita del usuario sobre la alternativa de un
  ícono por sindicato, que hubiera exigido generar el manifest de forma
  dinámica según sesión -- mucho más complejo, con casos borde como qué
  ícono mostrar en pluriempleo antes de elegir sindicato).
- **Bug real encontrado armando esto: el service worker no podía pedir
  scope `/app`**: un service worker registrado desde `/static/sw.js` tiene
  como scope máximo permitido la carpeta donde vive el archivo
  (`/static/`) -- pedir `{scope: "/app"}` desde ahí lo rechaza
  (`SecurityError`, la promesa de `register()` rechaza sin caer a ningún
  scope por default). Fix: ruta nueva `GET /sw.js` (main.py, servida desde
  la raíz) que devuelve el mismo archivo `static/sw.js` con el header
  `Service-Worker-Allowed: /app` -- `pwa.js` registra contra `/sw.js`, no
  `/static/sw.js`. Confirmado con `navigator.serviceWorker.getRegistrations()`
  en el navegador: `scope: ".../app", active: true`.
- **El service worker NO cachea nada, a propósito**: solo existe para
  cumplir el requisito de instalabilidad de Chrome/Android (manifest +
  HTTPS + service worker registrado). Cada `fetch` hace pass-through
  directo a la red (`event.respondWith(fetch(event.request))`). Se decidió
  así porque Render redespliega con cada push -- un service worker que
  cacheara el HTML/JS de la app dejaría a un trabajador "pegado" en una
  versión vieja sin que se note, silenciosamente. Si en el futuro se
  quiere soporte offline real, hay que diseñar la invalidación de cache
  atada a la versión de deploy (`version.py`), no antes.
- **Banner de instalación, discreto y con cadencia** (`static/pwa.js`,
  cargado solo en `trabajador.html` -- la portada solo registra el service
  worker, no muestra el banner, decisión explícita del usuario: "que ya
  vio la app funcionando antes de que le pidan instalarla"):
  - **Android/Chrome**: captura `beforeinstallprompt` (`e.preventDefault()`
    + se guarda el evento), muestra a los 1.5s una barra fija angosta
    arriba de la tabbar (`bottom:calc(76px + env(safe-area-inset-bottom))`
    -- el primer intento la superponía a la tabbar, corregido) con texto +
    botón "Instalar" (dispara `e.prompt()` real) + botón cerrar. Si el
    usuario instala (`outcome === "accepted"`), no se cuenta como
    descarte; si cierra o el prompt nativo se descarta, sí.
  - **iPhone/Safari**: no existe `beforeinstallprompt` en iOS -- se
    detecta por `navigator.userAgent` (`/iPhone|iPad|iPod/`) y se muestra
    la misma barra pero con instrucciones manuales ("tocá Compartir y
    elegí 'Agregar a inicio'") en vez de un botón que instale de verdad --
    no hay forma de automatizar esa parte desde JS en Safari.
  - **Cadencia**: `localStorage` (clave `colm3na_pwa_instalar`, sin tocar
    la base de datos -- es puramente del lado del cliente, por diseño, no
    hace falta que sobreviva a un cambio de dispositivo). Se vuelve a
    mostrar recién a los 7 días del último aviso, y deja de mostrarse
    después de 5 descartes en total (decisión del usuario: "cada semana,
    con tope"). Si la app ya está instalada
    (`matchMedia('(display-mode: standalone)')` o `navigator.standalone`
    en iOS) no se muestra nunca, sin importar la cadencia.
  - Solo corre en `/Android|iPhone|iPad|iPod/` -- en desktop no se ofrece
    instalar (el pedido fue específicamente sobre el teléfono).
- **Verificado en el navegador** (no simulado): registro real del service
  worker con el scope correcto, `beforeinstallprompt` disparado a mano
  (evento sintético con `prompt`/`userChoice` mockeados) mostrando el
  banner de Android y confirmando que "Instalar" + descartar incrementa
  `descartes`/actualiza `ultimoAviso` en `localStorage`; user-agent de
  iPhone simulado mostrando la tarjeta instructiva; tope de 5 descartes
  probado subiendo el contador a mano -- confirmado que a partir de ahí
  no se vuelve a mostrar aunque se dispare el evento de nuevo.
- **Test automatizado** (`test_pwa.py`): `/sw.js` responde 200 con el
  header `Service-Worker-Allowed: /app` y content-type de JavaScript;
  `manifest.json` es JSON válido con `scope`/`start_url` correctos; los 3
  íconos que declara el manifest existen y responden 200.

### Ajuste post-deploy (mismo día): cadencia más generosa + link fijo
El usuario probó en un Android real: el banner apareció, tocó "Instalar",
el diálogo nativo se cerró sin confirmar (probablemente sin querer) y el
banner no volvió a aparecer -- comportamiento esperado del código original
(7 días de enfriamiento desde el primer descarte), pero demasiado
agresivo para un descarte accidental tan temprano.

- **Cadencia en dos fases**: los primeros `PWA_TOPE_RAPIDO` (5) descartes
  reintentan al día siguiente (`PWA_DIAS_RAPIDO`); de ahí en más pasa a
  `PWA_DIAS_SEMANAL` (7 días), hasta un tope total `PWA_TOPE_DESCARTES` (8)
  -- ya no cuesta una semana entera errarle al primer intento.
- **Link fijo, independiente de la cadencia** (`#pwa-link-fijo`,
  `_pwaCrearLinkFijo()`): pastilla chica y discreta, abajo a la izquierda
  (simétrica a los botones flotantes de Inicio/Salir que ya viven abajo a
  la derecha, sin superponerse), que NO depende de `localStorage` ni de la
  cadencia -- una vez que Chrome dispara `beforeinstallprompt` (o siempre,
  en iOS, que no tiene ese evento) queda ahí de forma permanente hasta que
  la app se instala. Pedido explícito del usuario ("que le quede el link
  por si le pasa lo mismo"): si el banner grande se cierra por error, el
  trabajador conserva una forma de reintentar sin esperar la cadencia.
  Reusa el mismo evento `beforeinstallprompt` guardado (`_pwaDeferredEvento`,
  variable de módulo) que ya capturó el listener del banner automático --
  no hace falta que el navegador lo dispare dos veces.
- Verificado en el navegador: se cierra el banner grande (mismo flujo que
  reportó el usuario) y se confirma que el link fijo sigue en pantalla y
  que tocarlo dispara `prompt()` de nuevo sobre el mismo evento guardado.
- **Versión**: solo `VERSION_TRABAJADOR` se incrementó (0.14.20 → 0.15.20)
  -- es la única de las tres apps que tocó esta feature; `VERSION_ADMIN`/
  `VERSION_PLATAFORMA` quedaron sin cambios a propósito, a diferencia de
  otras veces que las tres se movieron juntas por coincidir en el mismo
  deploy.

**Límite real descubierto después de este deploy, con fix**: probando en
un Android real, después del primer descarte del diálogo nativo, ni el
banner ni el link fijo volvieron a aparecer -- con la versión nueva ya
confirmada desplegada (`0.15.20` visible en "Acerca de") y la app
efectivamente NO instalada. Causa: **Chrome tiene su propio enfriamiento
interno para `beforeinstallprompt`**, separado por completo de la
cadencia que maneja `pwa.js` -- después de que el usuario descarta el
diálogo nativo de instalación, Chrome puede dejar de disparar ese evento
en el origen por un tiempo (protección propia contra el spam de prompts),
y además no lo dispara necesariamente apenas carga la página: en otra
prueba del usuario apareció recién al navegar a "Ver mis recibos
verificados", varios segundos después de entrar -- Chrome exige cierto
"engagement" antes de decidir ofrecerlo, no es instantáneo. El bug real
de diseño (no solo del navegador): tanto el banner como el link fijo
dependían los dos de que ese evento se disparara -- si Chrome no lo
dispara nunca en la sesión, el link quedaba mudo (invisible), sin ninguna
forma de instalar.

**Fix**: `_pwaCrearLinkFijo()` ahora se llama SIEMPRE al principio de
`initBannerInstalar()` (mobile + no instalada), sin esperar ningún
evento -- ya no vive adentro del listener de `beforeinstallprompt`. Su
acción (`_pwaAccionLinkFijo()`) resuelve en tres pasos: iOS → instrucción
de Compartir de siempre; Android con evento ya capturado
(`_pwaDeferredEvento`) → dispara el diálogo nativo directo; Android SIN
evento capturado (Chrome no lo disparó todavía, o nunca) → instrucción
manual nueva ("tocá ⋮ y elegí 'Instalar app'"), que siempre funciona
porque ese menú de Chrome no depende de `beforeinstallprompt` -- es la
vía de instalación nativa del navegador, presente en cualquier sitio que
cumpla los requisitos de instalabilidad (manifest + service worker +
HTTPS), dispare o no el evento. Verificado en el navegador: el link
aparece de inmediato al cargar la página SIN disparar el evento, y
clickearlo sin evento capturado muestra la instrucción manual (antes,
en ese mismo escenario, no pasaba nada -- el link ni siquiera existía en
el DOM).

## Ícono oficial de Colm3na + logo de plataforma en dos versiones (2026-08-25)
El usuario pasó el manual de marca real (`MANUAL DE MARCA COLM3NA.pdf`):
paleta cerrada (`#001b3d` azul marino, `#ffffff` blanco, `#ffa100` naranja,
"usar con alto contraste y sin degradados") y el logo principal (3
hexágonos en naranja con nodos/líneas tipo circuito + wordmark "Colm3na",
la "3" siempre en naranja) en dos usos permitidos: sobre blanco (texto
navy) y sobre navy (texto blanco). Dos pedidos en uno: (1) reemplazar el
ícono transitorio de la PWA por el oficial, y (2) que el logo de la
plataforma pueda tener DOS versiones -- una para fondo claro, una para
fondo oscuro -- según dónde se muestre.

- **Extracción del arte real, no una aproximación a mano**: el logo del
  PDF es más detallado que el mockup transitorio anterior (nodos
  circulares + líneas conectando los hexágonos, sombreado sutil) --
  reconstruirlo a mano con Pillow hubiera sido impreciso. Se usó
  `pdftoppm -r 600` (poppler, ya instalado en el sistema) para renderizar
  la página del manual a 600dpi, y un recorte programático con Pillow/
  numpy: detección de la línea horizontal bajo cada título (para no
  incluir el título en el recorte), bbox del contenido no blanco para el
  logo sobre fondo claro, y chroma-key exacto del `#001b3d` (con
  tolerancia de 30 en distancia de color, para no comerse los bordes
  antialiaseados) para volver transparente el recuadro navy y quedarse
  solo con el ícono + texto blanco. Confirmado visualmente componiendo el
  resultado de vuelta sobre navy sólido -- sin flequillo de color raro en
  los bordes del texto blanco.
- **Ícono de la PWA**: mismo set de 5 tamaños de siempre
  (`static/icons/icon-192.png`, `icon-512.png`, `icon-512-maskable.png`,
  `apple-touch-icon.png`, `favicon-64.png`), ahora generados recortando
  SOLO el glifo de hexágonos (sin el wordmark) del arte oficial extraído y
  centrándolo en un cuadrado con fondo `#001b3d` -- reemplaza el ícono
  transitorio "Variante A" hecho a mano en la sesión anterior. `manifest.json`
  no cambió (mismos nombres de archivo, mismo `name`/`short_name` "Colm3na").
- **Logo de plataforma, dos variantes** (`ConfiguracionPlataforma` en
  db.py, migración `958e950a78f0`): se agregaron `logo_oscuro`/
  `logo_datos_oscuro`/`logo_mime_oscuro` -- **sin renombrar** los campos
  existentes (`logo`/`logo_datos`/`logo_mime`), que pasan a significar
  implícitamente "para fondo claro". Menos riesgoso que una migración de
  rename, y compatible con lo que ya hubiera cargado un sindicato antes de
  esta feature. Ruta nueva `GET /logo-plataforma-oscuro` (mismo patrón que
  la ya existente `GET /logo-plataforma`). `POST /plataforma/marca` ahora
  acepta un segundo archivo (`logo_oscuro`), sin afectar al primero si no
  se sube uno nuevo (`test_subir_logo_oscuro_no_toca_el_claro`).
- **Dónde va cada variante, decidido por el fondo REAL de cada lugar, no
  por conveniencia**: los 3 colores de encabezado en marca.css (`.enc`,
  `header` de admin/plataforma) son siempre `var(--marca-base)`, que para
  la plataforma es `color_primario` sin validar como oscuro pero
  default `#152238` (dark) -- en la práctica siempre oscuro. Los 6 logins
  (`admin_login.html`, `trabajador_login.html`, `empresa_login.html`,
  `plataforma_login.html`, `elegir_sindicato.html`,
  `elegir_sindicato_empresa.html`) comparten el mismo `.caja` con degradé
  gris medio (`#bfc3bf → #9ea29d`), con luminancia percibida por encima
  del umbral de "oscuro" que ya usa `_es_oscuro()` en main.py (140/255) --
  se tratan como fondo claro. Resultado: 5 lugares con encabezado oscuro
  (`admin.html`, `trabajador.html`, `empresa.html`, `plataforma.html`,
  `plataforma_portada.html`) piden `/logo-plataforma-oscuro` con fallback
  en cadena (oscuro → claro → SVG estático, para no romper nada si todavía
  no se cargó la variante oscura); los 6 logins siguen pidiendo
  `/logo-plataforma` sin cambios.
- **Panel de plataforma** (`/plataforma` → "Marca de la plataforma"): dos
  campos de carga separados, cada uno con su propia vista previa (la del
  logo oscuro se previsualiza sobre una miniatura de fondo navy, no blanco,
  para que se vea legible de entrada).
- **Bug de metodología de tests redescubierto armando esto (no es nuevo,
  pero no estaba documentado)**: correr un `test_*.py` con
  `.venv/Scripts/python.exe test_x.py` DIRECTO (sin pytest) NO pasa por
  `conftest.py` -- ese archivo solo se carga cuando pytest hace la
  recolección de tests. Como este entorno tiene `DATABASE_URL` real
  apuntando al Postgres de Docker en `.env` (ver "Desarrollo local con
  Postgres" más abajo), y `db.py` carga `.env` él mismo, correr un test
  directo así termina pegándole al Postgres de desarrollo real, no a un
  SQLite temporal aislado -- se nota con tests que asumen un estado
  "recién creado" (ej. `test_marca_por_defecto_sin_configurar`), que fallan
  la segunda vez que se corren si una corrida anterior ya escribió datos
  reales. Mitigación puntual (no un fix de código): anteponer
  `DATABASE_URL=` (vacío) al comando cuando se corre un test directo así:
  `DATABASE_URL= .venv/Scripts/python.exe test_x.py`. El `.venv` de este
  proyecto tampoco tiene `pytest` instalado (sí lo tiene el Python del
  sistema) -- por eso no alcanza con simplemente correr `pytest` en vez de
  `python` para esquivar el problema.


## "No pudimos verificar este recibo": el 500 genérico que mentía (2026-08-26)

**Síntoma reportado**: un recibo se leía bien (la IA devolvía todos los datos
y el preview los mostraba), y al tocar "Verificar" salía *"No pudimos
verificar este recibo. Probá con una foto más nítida o el PDF."* — hablando
de la foto, con un PDF nítido de una sola página. El mismo recibo había
validado bien un rato antes; entre medio, el admin del sindicato había
cargado el concepto de la cuota sindical que faltaba, más su fórmula.

**Qué era ese mensaje**: no era el lector de recibos. Era el `detail` del
handler global de excepciones (`error_no_manejado` en main.py), o sea el
texto que sale ante CUALQUIER excepción no manejada, en CUALQUIER ruta de la
app que responda por fetch. El frontend (`trabajador.html`) muestra el
`detail` tal cual. `/api/leer` había andado perfecto; lo que reventaba era
`/api/validar`, con un error de Python.

**Las dos causas posibles, las dos reproducidas con TestClient**:

1. **Un importe que la IA no pudo leer.** El extractor tiene instrucción de
   poner `null` en lo ilegible, y `validador.validar()` sumaba eso directo:
   `sum(m["importe"] for m in ingresos)` -> `TypeError: unsupported operand
   type(s) for +: 'int' and 'NoneType'`. Lo mismo con un importe que venga
   como texto, o si falta la clave `lineas`.

2. **Una fórmula mal escrita.** `_evaluar()` corre `eval(expr)` sin red. Una
   fórmula guardada como `0,015 * base_remunerativa` (coma decimal),
   `1.5% * base_remunerativa` (el signo %) o con una variable inventada tira
   SyntaxError/NameError/TypeError y tumba la verificación entera.

**Por qué apareció justo después de cargar el concepto** (vale para las dos
causas, y es lo que explica el "antes andaba"): una línea del recibo solo
entra en las sumas si matchea contra el catálogo, y una fórmula solo se
evalúa si su concepto está en el recibo (`if codigo not in importe_por_codigo:
continue`). Mientras el concepto sindical no existía, esa línea era
"desconocida" (iba a `avisos`, sin tocar ninguna cuenta) y la fórmula ni
existía. Al cargar el concepto, la línea pasó a matchear y la fórmula a
evaluarse: recién ahí el dato sucio o la expresión rota llegaron a ejecutarse.
Un dato malo puede quedar dormido meses y detonar el día que alguien carga un
concepto, que es el peor momento y en la pantalla equivocada — la del
trabajador, no la del admin que lo cargó.

**Lo que se arregló (v0.17.21 / 0.16.21)**:

- `validador.a_numero()`: TODO importe que entra al motor pasa por ahí.
  Convierte números y texto ("$ 1.234,56", "(1500)"), y ante cualquier
  ambigüedad devuelve None en vez de arriesgar un número equivocado — un
  importe mal leído en silencio es peor que uno declarado ilegible.
- `validador.lineas_legibles()`: las líneas sin importe numérico quedan
  AFUERA de los cálculos (no valen $0, que inventaría discrepancias falsas) y
  se informan en una alerta nueva, `importe_ilegible`. Los totales impresos
  ilegibles se saltean, igual que cuando el recibo no los trae.
- El `_evaluar()` de cada fórmula va dentro de un try: si la expresión está
  rota se saltea ESE chequeo con una alerta `formula_invalida` y el resto del
  recibo se verifica igual. También se blindaron `tolerancia`, los valores del
  tope y `tope_sindical_pct` contra un None en la base.
- `validador.error_de_expresion()` + POST `/admin/formula`: la expresión se
  prueba con valores de juguete ANTES de guardarla y, si no evalúa, no se
  guarda: vuelve al panel con el motivo en castellano ("el decimal se escribe
  con punto", "no existe la variable 'X'"). El error lo ve ahora el admin que
  la escribe, en el momento en que la escribe.
- El mensaje del handler global dejó de hablar de recibos y fotos: cubre toda
  la app (trámites, notificaciones, aportes), así que ahora dice que hubo un
  error inesperado. La excepción se sigue logueando completa.

**Tests**: `test_validador_robusto.py` (datos sucios de la IA + fórmulas
rotas) y `test_formula_expresion_ruta.py` (la ruta no guarda lo que no
evalúa).

**Detalle de datos que salió a la luz de paso**: la fórmula cargada tenía
target `288-01` mientras la línea del recibo trae `288-001`. Con un código
que no matchea, la fórmula no valida nada: reporta "el recibo no incluye
ese concepto" aunque el concepto esté. El panel ya marca con un chip
"⚠ código inexistente" las fórmulas cuyo target no existe en el catálogo,
pero no puede detectar un código que existe y está mal tipeado.

### Códigos de error propios (misma tanda)

Pedido directo del usuario a partir de este bug: *"quiero saber si en
cualquier caso de error no va a decir que no pudo leer el recibo... sugiero
usar una lista de códigos de Error Propio que sepamos exactamente qué es"*.

`errores.py` es el catálogo: código -> (status HTTP, mensaje). Se lanza con
`raise ErrorApp("E-...")`, y el código viaja al frontend junto al mensaje;
la pantalla lo muestra en chiquito debajo (`.cod-error`). Reglas:

- **"Probá con otra foto" es exclusivo de los errores REALES de lectura**
  (E-RECIBO-01/02 y E-APORTE-01/02). Ningún otro error puede sugerirlo.
  Hay un test que lo verifica sobre el catálogo entero, así que un mensaje
  nuevo mal redactado lo rompe.
- **E-INTERNO-00 es el único que admite no saber qué pasó** y por eso es el
  único que lleva `ref`: 8 caracteres que se imprimen junto al traceback en
  el log (`[E-INTERNO-00 ref=xxxxxxxx] POST /ruta`) y se le muestran a la
  persona. Con ese `ref` se encuentra el traceback exacto en Render sin
  adivinar el horario. Los POST de página completa (`/admin`, `/plataforma`)
  lo reciben en la URL del redirect y lo muestran en el aviso.
- **`CODIGO_POR_RUTA`** permite que una excepción no prevista en una ruta
  puntual diga algo cierto igual: `/api/validar` -> E-RECIBO-03 ("el recibo
  se leyó bien, falló la verificación"), porque ahí mandar a sacar otra foto
  sería mentira -- la lectura ya había pasado, en `/api/leer`.

**El catálogo del sindicato también dejó de tomarse como confiable** (lo
planteó el usuario: "quizá también haya que chequear el concepto y todos los
datos, alias, códigos etc"). `_clave()` pasa todo código a texto y le saca
espacios (un `"288-001 "` con un espacio al final no matcheaba NADA y no
había forma de darse cuenta mirando la pantalla); `_alias_de()` aguanta que
la columna JSON tenga un texto suelto en vez de una lista -- antes eso se
iteraba LETRA POR LETRA y metía entradas de un caracter en el índice de
matcheo, que es peor que fallar: hacía matchear líneas contra el concepto
equivocado, en silencio. `normalizar()` acepta cualquier tipo, y las líneas
que no son diccionario se ignoran.

**Tests**: `test_codigos_error.py`.

## Panel Sindical — dashboard del admin de organización (2026-08-29)

Especificación rectora: `docs/DASHBOARD.md` + mockup navegable
`docs/dashboard-sindical.html` (datos ficticios, paleta demostrativa).
Branch `feature/dashboard-sindical`, dos fases estrictamente secuenciales.

**Decisiones cerradas con Sd antes de codificar** (una pregunta por vez):
1. Consultas del bot: se REUTILIZA `ConsultaConvenio` del piloto RAG
   (+columna `tema`, NULL en lo ya registrado) en vez de crear la tabla
   nueva que pedía el documento — el doc decía "el bot no existe" pero el
   piloto ya registraba cada pregunta.
2. Resultado de validación: DOS estados (OK / con diferencias). "En
   revisión" no existe a nivel recibo (lo más parecido, `Reporte`, no tiene
   FK al recibo) y se descartó en vez de inventarlo.
3. Tipos de notificación: los reales (`origen` manual="Comunicaciones" /
   sistema="Trámites"), no los 4 del mockup; siempre desglosado leídas vs.
   no leídas (dato real en `NotificacionDestinatario.leida_en`).
4. KPI "Usuarios activos" del mockup → "Afiliados registrados":
   `registrado=True` sobre el padrón total. Es una foto (sin filtro de
   fecha); seccional y empresa sí lo recortan.
5. Módulo `"dashboard"` opt-in. A futuro habrá STD (KPIs+gráficos) y PRO
   (además el explorador), EXCLUYENTES: por eso el explorador se gatea con
   `_exigir_dashboard_detalle` (helper propio) — la diferenciación futura
   es cambiar solo ese helper.

**Fase 1 — datos.** El hueco grande era `ReciboVerificado`: todo lo
analítico vivía adentro del JSON `detalle`, y `fecha` se guardaba como
"dd/mm/AAAA HH:MM" (no ordenable — no se puede filtrar un rango con eso).
Columnas nuevas backfilleadas parseando `detalle`: `procesado_en`
(ordenable), `cuit_empleador` (normalizado a dígitos con
`validador._norm_cuil`), `categoria` (texto libre del recibo, NO hay
catálogo CCT: el filtro es por valor y el select se puebla con los
distintos del tenant), `formato`, `bruto`, `monto_diferencia` (suma de
|diferencia| de las fórmulas que no dieron — las discrepancias de texto no
traen monto), `fecha_ultimo_deposito` (con eso el semáforo por empresa es
`MAX()` por CUIT). `Tramite.resuelto_en` con backfill EXACTO desde
`actualizado` (un trámite terminado queda bloqueado, su `actualizado`
congelado ES la fecha de terminación). Estados del dashboard: iniciado →
abierto; en_tratamiento/respondido/espera_info → en proceso; terminado →
resuelto (CASE portable en SQL). 4 migraciones reversibles verificadas
up/down/up. Índices compuestos `(sindicato_id, fecha)` en recibos/trámites/
notificaciones/consultas + `(sindicato_id, cuil)` en trabajador (el join a
seccional está en casi todo).

**dashboard.py**: agregados 100% en SQL portable (SQLite para tests,
Postgres real), fechas como strings ordenables comparadas por rango (usa el
índice en los dos motores), `substr(col,1,10)` para agrupar por día,
semanas plegadas en Python (≤366 filas). Aislamiento EN el WHERE: el
`sindicato_id` sale siempre de la cookie; un id de seccional/empresa ajeno
filtra a NADA (los ids de empresa se resuelven a CUITs DENTRO del tenant,
y una lista que no resuelve mete un valor imposible, nunca "sin filtro").
Privacidad en el CASE del SQL: `CASE WHEN enviado_sindicato THEN nombre
ELSE NULL` — el dato de un recibo no enviado ni sale de la base.

**Medición (criterio <1 s con 50.000 recibos)**: `medir_dashboard.py`
siembra un tenant sintético en el Postgres local y mide por HTTP real.
Peor endpoint: 80 ms. DOS bugs del propio script en el camino: (a) el
usuario admin sintético era no-numérico y el login de /admin normaliza a
dígitos → nunca matcheaba; (b) medir recién sembrado dio 5,7 s en UN
endpoint porque el planificador no tenía estadísticas (autovacuum no había
corrido) — con `ANALYZE` explícito, 40 ms. El EXPLAIN muestra el índice
compuesto en rangos selectivos; con rangos que matchean ~76% del tenant el
planificador elige seq scan y ahí ES la elección correcta.

**Fase 2 — interfaz.** `templates/dashboard.html` + `static/dashboard.js`
+ Chart.js 4.4.9 VENDOREADO en `static/chart.umd.min.js` (nada de CDN;
`Cache-Control: public, max-age=3600` para `/static/` vía el middleware
existente + sello `?v=` en la URL, mismo patrón que /logo). Página propia
`/admin/dashboard` (patrón: link en la tira de pestañas de /admin y
tarjeta en /admin/inicio, gateados por módulo). Tipografía del sistema de
diseño (system-ui + Barlow Condensed para cifras grandes, ui-monospace
tabular para números), colores de marca del tenant, estados con los
colores fijos, y `--destacado` (default #E5188F, editable por sindicato
SOLO desde plataforma) EXCLUSIVAMENTE para selecciones/filtros activos.
Un solo objeto de estado; cada cambio = UNA ronda de fetches en paralelo
con debounce de 250 ms y AbortController; error por panel con "Reintentar"
sin tumbar el resto; estado serializado en la query string (link
compartible entre dirigentes, restaura filtros/pestaña/rango al abrirlo);
carril de consultas decidido en el SERVIDOR (flag apagado → ni el KPI ni
el panel ni la pestaña llegan al HTML). Contadores de pestañas del
explorador: la activa con su página completa, las demás con `page_size=1`
(solo el total). Cross-filtering igual al mockup, con dos adaptaciones:
la dona tiene 2 segmentos, y la fila "Sin seccional" de trámites solo
filtra estado (no hay valor de filtro para NULL).

**Verificación en navegador** (server real + tenant de 50.000): vista
inicial Hoy, presets, calendario pintando rangos que cruzan meses y
futuros deshabilitados, cross-filtering de los 4 gráficos actualizando
KPIs+chips+explorador+URL coherentes, "Ver más" paginando en servidor,
quitar chips de a uno, Reiniciar dejando todo idéntico al estado inicial,
estado vacío accionable, sin scroll horizontal en angosto y cero errores
de consola. Detalle del entorno: con el panel del navegador oculto no
corre requestAnimationFrame, así que Chart.js no anima y su hit-testing
interno queda congelado — los clicks de canvas se verificaron invocando
los handlers `onClick` como los llama la librería (con la página visible
anima normal).

**Tests**: `test_dashboard.py` (32) — privacidad y aislamiento
innegociables (incluye manipulación de query params y barrido crudo del
JSON de cada respuesta), validación de rangos, flag del bot (404 +
invisible en HTML), paginación, agregados, config de plataforma, página y
navegación gateadas, Chart.js vendoreado con cache.

## Ajustes del Panel Sindical, lotes de datos y robots E2E (2026-08-31)

Todo esto salió DESPUÉS de que el Panel Sindical ya estaba en producción,
como pedidos sucesivos de Sd mientras lo usaba con datos reales.

**Ajustes del tablero.** (a) La zona de filtros se confundía con los paneles
de datos: ahora tiene fondo gris suave con trama de puntos, y dejó de
solaparse con el encabezado (antes montaba 44px sobre él). (b) El semáforo de
aportes NO se eliminó (primera reacción de Sd fue sacarlo por poco fiable):
se aclaró en su subtítulo que se basa en la fecha de último depósito que solo
imprimen los recibos del formato nuevo, todavía pocos en relación al total.

**Modal "Ver" por fila del explorador.** El explorador mostraba filas pero no
dejaba ver el caso. Endpoints nuevos (`detalle/recibo/{id}`,
`detalle/tramite/{id}`, `detalle/notificaciones`,
`detalle/notificacion/{id}/destinatarios`, `detalle/consulta/{id}`), todos
detrás de `_exigir_dashboard_detalle` (el mismo gate que separará STD/PRO).
Lo importante: **la privacidad se aplica también acá y en el servidor** — el
detalle guardado de un recibo tiene la identidad adentro del JSON, así que
`dashboard.detalle_recibo` borra nombre/CUIL/legajo antes de responder cuando
el recibo no fue enviado voluntariamente; hay un test que planta esos datos en
el JSON y verifica que no salen.

El modal de notificaciones necesitó DOS rondas: la primera mostraba remitente
y conteos, y Sd lo rechazó ("así no sirve") porque faltaba lo esencial — a
quién se dirigió y qué decía. Quedó: destino legible (seccionales/CUILes/
empresas resueltos a nombres), el mensaje completo, lecturas del envío total
más la porción de esa seccional, y un último nivel "Destinatarios (N)" que
lista persona por persona con su fecha de lectura.

**Lotes de datos sintéticos.** Primero `cargar_lote_uom.py` (específico), y
después `cargar_lote_sindicato.py` (cualquier sindicato, `--sindicato`). La
decisión de diseño que los hace útiles: los recibos no se fabrican con
números inventados, se arman con el catálogo real y se AUTOCORRIGEN contra el
validador — se valida, se ajusta cada aporte al "esperado" que devolvió el
motor, y se repite hasta 4 veces (por si una fórmula referencia a otra). Así
el 80% "OK" sale OK con cualquier catálogo, y los errores del 20% se inyectan
después sobre un recibo ya correcto. Medido contra AEFIP real (17 conceptos,
4 fórmulas): 79,9% OK / 20,1% con discrepancias, sin tocar nada.

La segunda ronda del lote fue por otro rechazo de Sd: los trámites tenían
título pero formularios vacíos y ningún diálogo, así que servían para el
tablero pero no para mostrar contenido. Ahora los 5 tipos tienen campos
temáticos, respuestas coherentes con el tema, y el ida y vuelta
sindicato↔afiliado según cuánto avanzó el trámite.

**Bug latente encontrado acá** (anotado en BACKLOG, no arreglado): el
`numero_expediente` es único en TODA la plataforma pero su prefijo sale del
código del TipoTramite y el correlativo se cuenta por tipo — dos sindicatos
que usen el mismo código ("F01") chocan y `db.crear_tramite` agota sus 25
reintentos y revienta. El lote lo esquiva prefijando la sigla del sindicato.

**Robots E2E con Playwright** (`e2e/`, ver su README). Tres peleas con el
entorno, todas documentadas porque son del tipo que se vuelve a olvidar:

1. *No se generaban video ni traza.* Los contextos creados a mano con
   `browser.new_context()` (necesarios para simular dos personas) no heredan
   la grabación que pytest-playwright arma para la fixture `page`. Fix: la
   fixture `nuevo_actor`, que lee los flags y graba por actor.
2. *"No veo nada en vivo".* Con `--headed` la ventana se abre DETRÁS y
   `page.bring_to_front()` no alcanza: Windows impide que un proceso le robe
   el primer plano a otro (ForegroundLockTimeout). Verificado midiendo
   `GetForegroundWindow` durante una corrida. Fix: no pelear por el foco —
   `e2e/ventanas.py` marca cada ventana TOPMOST y la ubica en su franja; con
   dos actores, cada uno ocupa media pantalla y se ve el ida y vuelta.
3. *El resultado era ilegible* ("4 passed" y nada más). Fix: fixture
   `informe` con `paso()`/`dato()`, resumen por terminal y ficha
   `e2e/resultados/informe.html` que se abre sola con `--headed`. El resumen
   fuerza UTF-8 porque en cp1252 cada acento salía "?".

**Robot vivo**: `test_robot_tramite_guarderia.py`, el ciclo completo de un
trámite con dos actores (el trabajador lo presenta, el admin responde y lo
cierra, el trabajador ve la respuesta) contra el lote de AEFIP.

## Validaciones en formularios de Trámites — Fase 1: fija + consistencia (2026-09-01)

Primera fase de la capa de validaciones acordada con Sd: hasta acá un campo
de trámite aceptaba cualquier valor que pasara el tipo de dato (180 días o
9.000 días daban lo mismo). El diseño completo contempla cuatro FUENTES de
validación — `fija` (contra un valor prefijado), `lista` (datos cargados por
el admin), `sistema` (padrón/recibos/semáforo) y `externa` (API catalogada de
un sistema del sindicato) — y esta fase implementa `fija` + las reglas de
consistencia entre dos campos. Las fases siguientes están anotadas en
BACKLOG.md con sus decisiones ya cerradas.

### Decisiones de diseño (cerradas con Sd, no rediscutir)

- **Las validaciones NO son tipos de dato** (la idea original DATA/APIDATA
  se descartó): son una capa componible sobre el campo — un campo puede
  tener N validaciones de fuentes distintas a la vez.
- **`bloquea` vs `avisa`**: una validación bloqueante frena el envío con el
  mensaje del admin; una de "avisa" deja pasar y guarda el mensaje en
  `Tramite.advertencias`, visible para el operador en el modal del trámite
  (caja ámbar "Avisos del formulario"). No todo control debe frenar al
  trabajador: frenar de más lo empuja al teléfono, que es lo que Trámites
  vino a evitar.
- **En las listas se guardan hechos, no derivados** (regla para la fase
  `lista`): fecha de afiliación y no "antigüedad", que se pudre sola.
- **Validar tan cerca de la carga como se pueda**, pero el servidor decide:
  el on-blur del cliente es cortesía; `/api/tramite` re-evalúa todo.

### Dónde vive cada cosa

- **`validaciones_tramite.py`** — motor puro, sin base de datos:
  `validaciones_saneadas()` / `reglas_saneadas()` (saneo al GUARDAR: una
  validación mal formada se descarta ahí, mismo criterio que
  `error_de_expresion` con las fórmulas — no explota meses después en la
  pantalla del trabajador) y `evaluar_envio()` (la única implementación de
  la evaluación). Operadores en ASCII (`<=`, `>=`, `<`, `>`, `==`, `!=`);
  solo campos `numero`/`fecha` son validables en esta fase; mensajes por
  defecto generados al guardar si el admin no escribe uno.
- **Modelo**: `CampoTramite.validaciones` (JSON, lista de
  `{fuente, operador, valor, mensaje, bloquea}`),
  `TipoTramite.reglas_consistencia` (JSON) y `Tramite.advertencias` (JSON)
  + los tres espejos de empleador. Migración `a1f5c2d94b18`.
- **Las reglas referencian campos POR ORDEN, no por id**: editar un tipo
  REEMPLAZA sus campos (ids nuevos en cada edición, ver
  `db.editar_tipo_tramite`) y una referencia por id quedaría colgada. En el
  constructor JS las reglas guardan REFERENCIAS DE OBJETO a los campos y se
  convierten a índice recién al serializar: sobreviven a reordenar y borrar
  sin remapear nada.
- **`POST /admin/tramite-tipo/probar`** — el banco de pruebas del
  constructor ejecuta `evaluar_envio()`, LA MISMA función del envío real
  (el criterio de `resolver_destinatarios` en Notificaciones: si el preview
  y el envío validaran distinto, nadie los compara y el error es
  silencioso). Sirve a los dos constructores; acepta módulo `tramites` o
  `empleadores`.
- **422 con `errores_campos`**: el envío rechazado devuelve, además de la
  lista de errores, un mapa `{campo_id: mensaje}` para pintar el error
  debajo del campo exacto.

### Rediseño del constructor (estética "Expediente")

Elegida por Sd entre 3 propuestas (mockup en
`disenos/constructor-tramites-propuestas.html`, pestañas "Definitiva" y
"Trabajador"): ficha con **lomo numerado** (el número es el orden real y es
el agarre del drag), sellos BLOQUEA/AVISA, secciones en condensada, y a la
derecha **el teléfono del afiliado** con el banco de pruebas integrado: los
campos de la vista previa son EDITABLES con datos de prueba y "Probar el
formulario" sella el veredicto sobre la pantalla del celular (rojo "No se
puede enviar" con el primer error / verde "Listo para enviar", avisos en
ámbar debajo). Se quitó el `pointer-events:none` que hacía inertes los
inputs de la vista previa. Los dos constructores (trabajador y empresa)
siguen en namespaces JS separados (decisión ya tomada); las funciones
NUEVAS que solo renderizan (`htmlValidacionesCampo`, `htmlCampoPreview`)
sí se comparten parametrizadas por sufijo, como el chat por `familia`.

### Rediseño de la pantalla del trabajador

Pedido explícito de Sd ("que no parezca un formulario sin diseño") +
aplicar el sello. Dentro del lenguaje del trabajador (encabezado oscuro de
marca, interior claro):

- **Carátula**: gradiente base→primario con el grano del rediseño Nike,
  título en condensada mayúscula, código como chip mono y "EXP — se numera
  al enviar".
- **Progreso vivo**: "Completaste N de M" con barra en acento (separador y
  booleano no cuentan: el booleano siempre "está respondido" e inflaría).
- **Validación al salir del campo**: espejo JS de `evaluar_envio` (fija +
  consistencia), tilde verde con pop o el mensaje del sindicato en rojo;
  los "avisa" se muestran en ámbar sin frenar. Enviar con errores sacude el
  botón y scrollea al primer campo mal.
- **El sello**: al enviar OK cae "ENVIADO · EXP … · fecha" sobre el
  formulario (animación con `prefers-reduced-motion` contemplado) y el
  número queda grabado en la carátula; después se abre el detalle.

### Verificación

`test_validaciones_tramite.py` (9 tests: motor puro, saneo, rutas de alta,
envío 422 con `errores_campos`, advertencias persistidas, banco de pruebas,
espejo empleador). Regresiones: `test_tramites.py`,
`test_tramites_empresa.py`, `test_dashboard.py`, `test_modulos.py`,
`test_codigos_error.py`, `test_notificaciones_empresa.py`,
`test_cargar_demo_empleadores.py` — todos verdes. E2E `pytest e2e/ -q`:
4/4, el robot completó el ciclo entero del trámite de guardería contra el
formulario rediseñado. Flujo manual verificado en el navegador con el tipo
"F07 UOM · Licencia por cuidado de familiar" sembrado en el Postgres local
(validación en vivo, envío bloqueado, aviso ámbar, sello, advertencia en el
modal del admin).

## Validaciones de Trámites — ajustes post-estreno (2026-09-01, tarde)

Reportados por Sd probando la Fase 1 recién desplegada:

- **El 500 al editar un tipo con trámites presentados (E-INTERNO-00) era un
  bug PREEXISTENTE de Trámites**, no de la Fase 1: `editar_tipo_tramite`
  borraba y recreaba los campos, y con trámites ya enviados
  `RespuestaTramite.campo_tramite_id` los referencia — Postgres rechaza el
  DELETE por FK. Nunca se vio porque los tests corren en SQLite (que no
  exige FKs sin PRAGMA) y nadie había editado un tipo con trámites. El fix:
  la edición **sincroniza por id** (el campo que vuelve con su id se
  actualiza en el lugar y conserva sus respuestas; el nuevo se crea), y un
  campo quitado que ya tiene respuestas se marca **`retirado`** (columna
  nueva, migración `b7e3d1a5c942`) en vez de borrarse: sale del formulario
  pero el detalle de los trámites viejos conserva su etiqueta. El
  constructor ya mandaba el id de cada campo; `_campos_tramite_validos`
  ahora lo deja pasar (saneado como entero). Espejo completo en
  empleadores. Test: `test_editar_tipo_con_tramites_no_rompe_fk`.
- **Límite dinámico "hoy" en validaciones de fecha**: además de una fecha
  fija, el límite puede ser el DÍA DEL ENVÍO con margen — se guarda como
  `hoy` / `hoy+N` / `hoy-N` y se resuelve AL EVALUAR
  (`_limite_comparable`), nunca al guardar (un "hoy" resuelto al guardar se
  pudre solo). UI del constructor: selector "una fecha / el día del envío /
  días después / días antes" + días. Casos: "Fecha desde ≥ el día del
  envío" = no antedatar; "≥ 10 días después del envío" = anticipación
  mínima. El espejo JS del trabajador resuelve la fecha en hora LOCAL
  (nunca `toISOString`, que es UTC y de noche ya es "mañana"); el servidor
  usa `date.today()` — en Render eso es UTC, con la ventana 21:00–00:00
  argentina corriendo un día: mismo criterio que todo `datetime.now()` de
  la app, anotado y aceptado.
- **✗ roja simétrica al tilde**: en el formulario del trabajador el campo
  inválido muestra la ✗ en el mismo lugar y con el mismo pop que la ✓; el
  banco de pruebas del constructor también marca ✓/✗ por campo tras
  "Probar".
- **"Crear formularios" → "Crear / editar formularios"** (subtabs de los
  dos constructores + título de la ayuda, que además ganó secciones sobre
  validaciones y el banco de pruebas). El intercalado de filas subió de 5%
  a 9% del primario para que se note.

## Dashboard: filtro OK en el explorador + vista del afiliado en Comunicación (2026-09-01)

- **Elegir "OK" en la dona dejaba el explorador vacío**: `explorador_recibos`
  tenía clavado `r.estado != 'OK'` (el detalle nació como "recibos con
  diferencias", §3.3) y el filtro de resultado agregaba `r.estado = 'OK'` —
  contradicción, cero filas. Ahora el recorte aplica SOLO cuando no hay
  filtro de resultado: sin filtro el default sigue siendo el detalle
  accionable (con diferencias), con filtro responde lo elegido. Test:
  `test_explorador_recibos_filtrando_ok`; verificado contra el lote UOM
  (3.971 OK + 1.029 con diferencias = 5.000).
- **La estética del constructor de Trámites llegó a Noticias, Beneficios y
  Notificaciones**: títulos de sección en condensada (`.ct-secc`) y layout
  de dos columnas con **el teléfono del afiliado a la derecha** (`.vap-*`),
  que refleja EN VIVO lo que el admin escribe — la noticia como se ve en
  Novedades (con la imagen elegida vía FileReader), el beneficio como
  tarjeta de carrusel con el rubro sobre la imagen, y la notificación como
  le llega al trabajador (remitente, mensaje, chip de adjunto). Es solo
  cómo se VE (no valida nada); editar/cancelar refrescan el teléfono. Las
  imágenes ya guardadas no se cargan al editar (solo las recién elegidas) —
  simplificación aceptada.

## Formulario adjunto en el chat de Trámites (2026-09-01)

Pedido de Sd: el sindicato aprueba una reserva de turismo y quiere mandarle
al afiliado el formulario "Registro de pasajeros" desde el mismo chat, sin
decirle "andá a Trámites y buscalo".

- **`NotaTramite.formulario_id` (+ espejo empleador)**, migración
  `c9a2e4f7d581`. Int SIN FK a propósito: un tipo se puede borrar y el chat
  muestra "ya no disponible" en vez de impedir el borrado. El detalle
  resuelve `formulario_titulo`/`formulario_activo` en el momento.
- **Solo el admin adjunta**: en el modal de responder aparece un selector
  con los tipos ACTIVOS de la familia (trabajador o empresa). El saneo
  (`_formulario_para_chat` en main.py) descarta en silencio un id ajeno,
  inactivo o basura — mismo criterio que `_destinos_validos`. Una nota
  puede ir SOLO con el formulario (sin texto ni adjunto).
- **La tarjeta en el chat**: el trabajador/la empresa ven "📋 Título +
  botón Iniciar este trámite" que abre ese formulario directo (busca el
  tipo en su endpoint de tipos activos — un id ajeno simplemente no está).
  En el chat del admin la tarjeta queda como constancia de qué se mandó.
  La notificación del sistema avisa "te mandó un formulario".
- **Deep link** `/app?tab=tramites&formulario=<id>`: abre el formulario
  directo (sesión + módulo + tipo activo del sindicato mediante). Botón
  "Link" en la tabla de tipos del constructor para copiarlo — pensado para
  pegar en una notificación o una noticia. (Solo trabajador; en empresa la
  tarjeta del chat cubre el caso.)
- Test `test_formulario_adjunto_en_chat` en test_tramites.py (alta, nota
  solo-formulario, saneo de ids inválidos, tipo desactivado).

Nota de entorno del mismo día: Docker Desktop local entró en un loop de
"socket fantasma" (todo archivo de socket Unix creado queda imborrable:
`dockerInference`, `engine.sock`, etc. — driver afunix de Windows trabado).
Workaround: renombrar las carpetas `run`/`docker-secrets-engine` rotas; la
solución real es reiniciar Windows. No afecta producción.

## Formulario "para iniciar" en Noticias, Beneficios y Notificaciones (2026-09-01)

Extensión del formulario adjunto del chat a los tres canales de
comunicación (pedido de Sd: una noticia que abre una inscripción, un
beneficio con reserva, una notificación que exige completar datos). El
admin asocia un formulario y quien lo recibe ve **solo un ícono** (📋 en
círculo de acento) — el "completá los datos haciendo click acá" lo escribe
el admin en el propio texto, decisión explícita: sin campo de etiqueta.

- `formulario_id` en Noticia/Beneficio/Notificacion/NotificacionEmpleador
  (migración `d5b8c3e9f214`), int sin FK como en el chat. El saneo del alta
  reusa `_formulario_para_chat`; `db.formulario_activo_de()` decide si el
  ícono se muestra (tipo borrado/desactivado → desaparece, resuelto en cada
  lectura, no al guardar).
- Selector "Formulario para iniciar (opcional)" en los 4 formularios de
  admin (noticia/beneficio/notificación/notificación-empresa, cada familia
  con sus tipos) y el ícono visible en el teléfono del afiliado en vivo.
- Render del ícono: overlay de noticia (portada Y pestaña Novedades),
  overlay de beneficio, notificaciones del trabajador (modal de portada,
  vía deep link `/app?tab=tramites&formulario=`) y notificaciones de la
  empresa (apertura in-app con la maquinaria del chat).
- Tests: `test_formulario_para_iniciar_en_noticia` /
  `..._en_notificacion` (alta por ruta, exposición en API, tipo
  desactivado → ícono afuera, id basura → sin referencia).
- Verificado en vivo con el lote UOM: chat (adjuntar desde el modal →
  tarjeta → botón abre F07), noticia con ícono → deep link → formulario.

## Trámites encadenados por chat (2026-09-01, noche)

Pedido de Sd: si un trámite se SIGUE con otro formulario (aprueban la
vacante de hotel → mandan "Registro de pasajeros" por el chat), los dos
trámites tienen que verse vinculados en ambos chats, entre por el que
entre — y tanto el trabajador como el sindicato. Un formulario INICIADO
desde noticia/beneficio/notificación NO vincula (decisión explícita).

- `Tramite.origen_tramite_id` (+ espejo empleador), migración
  `e6c1d8f4a327`. Solo se setea cuando el formulario se abrió desde el
  formulario adjunto en el CHAT de otro trámite; el servidor valida que el
  origen sea un trámite del MISMO cuil/cuit y sindicato (cualquier otra
  cosa se ignora).
- El detalle expone `origen_tramite` y `derivados` (id, expediente,
  título, creado) y los cuatro chats (trabajador/empresa × usuario/admin)
  los insertan CRONOLÓGICAMENTE en el hilo como píldoras clickeables
  "⇄ Iniciado desde: EXP…" / "⇄ Desde este chat se inició: EXP…" que
  abren el otro trámite.
- **Bug encontrado al verificar**: el onclick inline de la tarjeta del
  chat referenciaba `tramitePanelActual` (un `let` del módulo) — los
  handlers inline evalúan en scope GLOBAL y tiraba ReferenceError. El id
  del trámite ahora viaja como literal en el render (variante nueva del
  hallazgo ya anotado sobre JS init y scopes).
- Se eliminaron los textos instructivos de los previews del admin ("Editá
  los datos de prueba…", "Así se va a ver en…") a pedido de Sd.
- Test `test_tramite_encadenado_desde_chat` (vínculo en ambos detalles +
  origen ajeno ignorado). Verificado en vivo: envío encadenado real desde
  el chat del F07, píldoras en las dos puntas y navegación entre ambos.

## Rediseño de los logins: credencial viva sobre colmena nocturna (2026-09-02)

Los 4 logins (trabajador, sindicato, empresa y plataforma) eran la cara de
la suite y habían quedado atrás del resto de la UI. Sd eligió entre 4
propuestas (mockup en `disenos/logins-propuestas.html`): la **credencial
viva** (opción 4) sobre el **fondo de colmena nocturna** (opción 1).

- **Fondo**: gradiente oscuro de la marca de plataforma con respiro verde
  agua, grano, y el panal de Colm3na respirando (opacity 9s) en dos
  esquinas. **Credencial**: banda superior miel→agua, logo real
  (`/logo-plataforma-oscuro` con la cadena de fallback estándar), chip de
  rol en condensada dorada, inputs oscuros con foco miel, botón ámbar en
  condensada, tira MRZ en monoespaciada y pie con claims por rol.
- **La miel (`#f0a01e`) es constante de Colm3na, NO el acento
  configurable**: es el ámbar del panal del logo (contenido fijo — Sd pasó
  el arte de referencia), y banda/chip/botón deben armonizar con él. El
  acento configurable de plataforma queda para los errores. Tinta y agua
  sí salen de la marca configurable.
- **Tilt 3D + brillo especular** que siguen al mouse: máx 2.5°/3°
  (CLAMP a [0,1] — sin él, el mouse lejos de la tarjeta la giraba 45°,
  encontrado al verificar), solo con `hover:hover` y sin
  `prefers-reduced-motion`; en mobile la credencial queda quieta. Entrada
  con fade+lift una sola vez.
- Los 4 archivos comparten el esqueleto (generado desde
  trabajador_login.html); forms, names y bloques de error se preservaron
  intactos — E2E 4/4 entrando por el login nuevo, y login real verificado
  a mano en los 4 roles. `plataforma_login.html` también entró en el
  rediseño aunque el pedido eran "las tres": dejarlo viejo desentonaba.

## Logo de Colm3na en el encabezado de la portada del trabajador (2026-09-02)

Pedido de Sd: la firma de la plataforma en la portada. Va a la DERECHA del
encabezado, discreta (24px desktop / 19px mobile, `.enc .logo-colmena` en
marca.css) — el gremio sigue mandando a la izquierda. SIEMPRE la versión
del logo para fondo oscuro: el encabezado es oscuro aunque la portada del
sindicato sea clara (probado con las dos variantes; el conditional por
portada_clara fue un primer intento y mostraba el logo de texto oscuro
invisible sobre el encabezado).

El mismo día: "no pudimos cargar tus trámites" en producción con el
usuario de prueba 27999999999 NO fue un bug de código — localmente la
carga anda perfecta — sino las 3 migraciones de los deploys del 09-01
(`c9a2e4f7d581`/`d5b8c3e9f214`/`e6c1d8f4a327`) sin aplicar en Render: el
modelo consulta columnas que la base de producción aún no tenía. Se
resuelve con `python -m alembic upgrade head` en la Shell de Render.

## Vínculo de trámites encadenados, rediseñado (2026-09-02)

Feedback de Sd sobre la primera versión (la píldora gris centrada): "muy
chico, muy insignificante" y sin respetar la regla del chat de que cada
mensaje muestra el avatar de quien lo produjo. Ahora el vínculo es una
BURBUJA del hilo: la presenta quien inició el trámite (el trabajador/la
empresa, de su lado y con su avatar; en el chat del admin, del lado de la
contraparte), y adentro va LA MISMA tarjeta del formulario adjunto
(blanca, filo de acento, rótulo arriba, botón ámbar "Abrir el trámite") —
concordancia gráfica por reutilización, con el expediente en monoespaciada.
Al armarla salió un TDZ real en renderChatTramiteAdmin: `etiquetaOtro` se
declaraba dentro del map después de mi uso — se subió al inicio de la
función.

**Adenda del mismo día — el logo gigante en mobile de producción**: el
tamaño de `.logo-colmena` vivía solo en marca.css, que se sirve con
`Cache-Control: max-age=3600` y SIN sello `?v=` — el navegador del celular
usó la hoja cacheada vieja (sin la regla) y la imagen quedó a tamaño
natural. El tamaño base ahora va INLINE en la plantilla (que no se cachea);
la regla de marca.css queda como refinamiento (19px en mobile). Ojo a
futuro: cualquier feature cuyo CSS nuevo viva solo en marca.css tiene esta
ventana de 1 hora — o se inline-a lo crítico, o se agrega sello de versión
al link (pendiente de decidir como patrón general).

## Bandeja de notificaciones + globo propio de Trámites (2026-09-02)

Dos cambios funcionales pedidos por Sd:

**1. La bandeja** (`/app/notificaciones`, `templates/notificaciones.html`):
reemplaza al modal de la portada por una página completa estilo casilla de
correo — agrupadas por día (Hoy/Ayer/fecha, encabezados en condensada),
no leídas destacadas (filo de acento, remitente en negrita, hora en
acento) y leídas atenuadas, filtros Todas/No leídas/Leídas + buscador por
texto o remitente. Expandir una fila la marca leída (optimista + POST al
endpoint de siempre); adjuntos y el ícono de formulario asociado se
conservan. Los datos salen del mismo /api/mis-notificaciones. La tarjeta
de la portada ahora es un link a la página; el modal viejo queda sin uso.
La empresa sigue con su pestaña ("eventualmente" migra, dijo Sd).

**2. Las novedades de un trámite ya no generan Notificacion**: el aviso va
en un globo PROPIO de Trámites (tarjeta de portada, pestaña de /app y
pestaña de /empresa) + punto de novedad en la fila del listado.
Implementación: `Tramite.visto_trabajador_en` / `visto_empresa_en`
(migración `f2a7b9c4d156`, backfill = visto). Semántica DETERMINISTA:
**NULL = hay novedad** — un cambio del sindicato (estado o nota) lo pone
en NULL; abrir el detalle o escribir una nota propia lo sella. Se descartó
comparar `actualizado > visto`: `actualizado` tiene granularidad de
MINUTO y dos eventos del mismo minuto se confunden (lo detectaron los
tests). `_notificar_cambio_tramite(_empleador)` quedan como no-op
documentado: son el gancho donde un canal push futuro se reconecta.
Tests de trámites/empresa adaptados al criterio nuevo.

## Notificaciones push a la PWA (2026-09-02)

Canal Web Push para las novedades de trámites: "Novedad en tu trámite
XXX — Tu sindicato actualizó el estado / te escribió en el chat". El click
abre el detalle directo (deep link nuevo `?tramite=EXP` en /app).

- **`push.py`**: módulo del canal. Se configura con 3 variables de entorno
  (VAPID_PRIVATE_KEY/VAPID_PUBLIC_KEY/VAPID_CLAIM_EMAIL); SIN ellas es un
  no-op silencioso (mismo criterio que ANTHROPIC_API_KEY ausente). El envío
  corre EN UN HILO (pywebpush es HTTP sincrónico, ~100-300 ms por
  suscripción, no puede colgar el request del admin) y una suscripción
  muerta (404/410) se borra sola. `pywebpush==2.5.0` en requirements.
- **`SuscripcionPush`** (migración `a9d4e7f2c831`): cuil + endpoint único +
  claves; un CUIL puede tener varias (teléfono y compu). Rutas
  `/api/push/clave-publica|suscribir|desuscribir`.
- **El gancho es `_notificar_cambio_tramite`**: el mismo punto que antes
  creaba Notificacion y quedó como no-op documentado esta mañana — ahora
  dispara el push. Solo trabajador; el espejo de empresa sigue no-op.
- **El service worker YA EXISTÍA** (instalabilidad de la PWA, /sw.js con
  scope /app y registro en static/pwa.js): se le sumaron los handlers de
  push y notificationclick sin tocar su decisión de NO cachear nada.
- **Política de permiso (acordada con Sd)**: si está sin decidir, se pide
  UNA vez cada 30 días, y siempre atado al PRIMER TOQUE en la página (iOS
  y Chrome exigen gesto). Si el usuario lo bloqueó: silencio total (el
  navegador tampoco permite re-preguntar). Con permiso dado, cada visita
  re-sincroniza la suscripción (idempotente). iPhone: solo iOS 16.4+ y con
  la PWA instalada; Android: instalada o en el navegador.
- **Otra vez el cache de 1 hora**: `pwa.js` cacheado sin la función nueva
  tiró ReferenceError en la llamada inline. Doble fix: sello `?v=2` en el
  include Y llamada con guarda `if (window.initPushTramites)` — regla
  aprendida: toda función nueva de un .js estático que se llama inline
  desde un template se llama CON GUARDA.
- test_push.py (apagado sin claves, CRUD de suscripción por ruta,
  endpoint inalcanzable no tumba el hilo).

**Adenda del globo de Trámites (2026-09-02, noche)**: Sd reportó que el
globito no aparecía en el teléfono tras probar el push. La lógica estaba
bien (verificado local: render inicial con el globo puesto). Eran dos
efectos de ciclo de vida: (a) tocar la notificación push abre el detalle
por el deep link y eso CONSUME la novedad — comportamiento correcto; y
(b) la PWA que vuelve del background no recarga, y los globos eran solo
server-rendered. Fix de (b): al volver la página a primer plano
(visibilitychange/pageshow) los globos de la portada (trámites +
notificaciones) y el de la pestaña de /app se refrescan solos.

## Rediseño "Hilo" de Notificaciones y Trámites del trabajador (2026-09-03)

Pedido de Sd: seguir la línea visual de los logins y el dashboard en las
dos pantallas que faltaban. Se hicieron 3 mockups en
`disenos/notificaciones-tramites-propuestas.html` (Casilla del gremio /
Expediente / Hilo, con conmutador UOM–La Bancaria) y Sd eligió **Hilo**,
la más "app" y la que mejor conversa con el push recién encendido.

**Bandeja (`templates/notificaciones.html`, `/app/notificaciones`)**:
franja oscura de marca bajo el encabezado con el título en condensada,
"N sin leer de M" y el link "Marcar todas como leídas"; chips Todas / No
leídas / Con adjunto + lupa que despliega el buscador. La lista es una
línea de tiempo: riel vertical, los días como hitos hexagonales (guiño a
la colmena) y cada aviso como burbuja con avatar del remitente
(iniciales + color estable derivado del nombre, saltea "de"/"la"). Las no
leídas laten con un punto de acento sobre el avatar. Expandir sigue
marcando leída (optimista + POST de siempre); adjunto y formulario
asociado van como acciones dentro de la burbuja. El filtro "Leídas" se
reemplazó por "Con adjunto" (más útil para buscar el PDF de la paritaria
que para ver lo ya leído).

- **Nuevo `POST /api/notificaciones/leer-todas`** →
  `db.marcar_todas_notificaciones_leidas(cuil, sid)`: solo las copias de
  ESE cuil y solo notificaciones de ESE sindicato (pluriempleo: las del
  otro gremio no se tocan). Test en `test_notificaciones.py`.

**Inicio de Trámites (`#tram-inicio` en `templates/trabajador.html`)**:
primero la tarjeta oscura **"Necesita tu atención"** con el trámite con
novedad más reciente: tipo en condensada, expediente + estado, el último
mensaje del sindicato (o "Cambió el estado a X" si lo último no fue un
mensaje) y los botones Responder / Abrir el trámite. "Responder" abre el
detalle y, ya cargado, el compositor del chat
(`responderTramiteDesdeInicio`). Después dos accesos grandes (Iniciar un
trámite, con la cantidad real de formularios; Buscar expediente, que
despliega el buscador de siempre — **`#tram-buscar-input`/`#tram-buscar-btn`
conservan sus ids**, el robot E2E solo suma el click al
`#tram-buscar-toggle`), chips Todos / En curso / Terminados con
cantidades, y la lista con barra de progreso de 4 tramos por trámite
(iniciado → en tratamiento → respondido → terminado; "esperan tu
respuesta" es el tramo 2 en color de alerta) y un pie con lo último que
pasó ("Tu sindicato: …", "Hay novedades", "Esperan tu respuesta").

- **`/api/tramites/mios` ahora trae `ultimo_mensaje`** (autor, texto,
  creado, tiene_adjunto, formulario_id) o null: `tramites_de_trabajador`
  resuelve las últimas notas de TODA la lista en una sola consulta y se
  las pasa a `_tramite_resumen` (parámetro opcional, el espejo de empresa
  no cambia). Test extendido en `test_tramites.py`.
- Prefijo `th-` en todo el CSS nuevo del inicio, para no pisar el detalle,
  el formulario ni el chat, que siguen iguales.
- Colores de estado siguen siendo los fijos de `ESTADO_TAG_COLOR` (nunca
  la marca); la etiqueta larga "A la espera de información del afiliado"
  se muestra corta ("Esperan tu respuesta") solo en el inicio.

Verificado a mano con el lote UOM (Lucía Gómez, 32 notificaciones / 18
trámites): hilo completo, expandir → POST leer, contadores, Responder →
modal con textarea, buscador plegado, filtros, y el globo de la pestaña
se apaga al abrir el detalle. Tests: notificaciones 16/16, trámites
16/16, espejos de empresa sin cambios (12/12 y 10/10).

**Adenda del mismo día — Tu Recibo y Credencial, al mismo esquema, sin
tocar contenido.** Pedido de Sd para dejar la app uniforme. En Tu Recibo,
la zona punteada con emoji se convirtió en la misma tarjeta oscura del
inicio de Trámites (kicker "Tu recibo", el texto "Foto o PDF de tu último
recibo" en condensada y el botón ámbar "Elegir recibo", que sigue siendo
el `<label for="archivo">` de siempre); "Ver mis recibos verificados" es
un acceso grande de una columna; el historial usa las filas `th-r`
(período · sindicato, fecha en monoespaciada y las mismas etiquetas de
siempre, ahora en una línea propia debajo para que el título no se
aplaste cuando hay tres). En Credencial se sumó el título "Credencial"
(las otras pestañas ya lo tenían) y el encabezado de la tarjeta toma el
degradé base→primario, el grano, el filo ámbar y el nombre del sindicato
en condensada, con el kicker "Credencial digital"; datos, filigrana, firma
y QR quedan idénticos. Preview, resultado de la verificación y el detalle
en modal no cambian.

**Segunda adenda (v0.27.02) — Mis Aportes y Capacitación.** Encabezado
oscuro compartido `.th-head` (degradé base→primario, grano, filo ámbar,
kicker en acento y título en condensada) sobre la tarjeta del semáforo
("Semáforo / Estado de tus aportes") y sobre la guía ("Guía / Entendé tu
nuevo recibo de sueldo", con el mismo párrafo introductorio como
subtítulo). Los dos pasos del semáforo apagado ("1 · Consultar en ARCA ↗"
y "2 · Subir captura de ARCA") son ahora los dos accesos grandes en fila,
con los mismos textos, el mismo link a ARCA y el mismo `<label
for="arca-file">`. Los subtítulos de la guía toman el estilo de los hitos
del hilo (condensada, tracking, línea) y las 4 secciones siguen como filas
numeradas. Colores del semáforo (verde/amarillo/rojo/gris), barras por
mes, leyenda y fuente: sin cambios. Título de pestaña "Mis aportes" /
"Capacitación" sumado como en Credencial.

**Tercera adenda (v0.27.03) — Novedades, portada y perfil.** La pestaña
Novedades de /app es ahora el mismo hilo que la bandeja: riel, un hito
hexagonal por día (agrupado en Jinja por `fecha_hora[:5]`, que viene como
"DD/MM HH:MM") y una burbuja por noticia con la imagen 1 como avatar (o el
ícono de novedades si no tiene), título, hora en monoespaciada y bajada;
mismo `abrirNoticia(id)` de siempre. En la portada se respetan el vidrio
y la variante clara/oscura: los títulos de las tarjetas de acceso pasan a
condensada en mayúsculas, los encabezados de sección ("Novedades",
"Beneficios") toman el estilo de hito con línea, y la fecha de cada
noticia va en monoespaciada color acento. El modal de perfil toma el
encabezado del esquema (degradé, grano, filo ámbar, el nombre del
sindicato como kicker y "Tu perfil" en condensada), etiquetas de campo en
mayúsculas con tracking y el botón "Guardar cambios" en condensada; los
campos, la foto, el lightbox y `/api/perfil` no cambian. El mismo
`.modal-notif-enc` lo hereda el modal viejo de notificaciones (sin uso).

## Esquema "Hilo" en Admin y Plataforma — parte 1 y 2 (2026-09-03, tarde)

Pedido de Sd: llevar el mismo esquema a todo Admin y Plataforma, por partes.

**Parte 1 — portadas** (`admin_portada.html`, `plataforma_portada.html`):
títulos de las tarjetas de acceso en condensada mayúscula, y un kicker en
acento ("Panel de administración" / "Panel de plataforma") arriba del
saludo. Vidrio, variante clara/oscura y la estrella "NUEVO" del Panel
Sindical quedan iguales.

**Parte 2 — cromo común de `/admin` y `/plataforma`** (CSS agregado al
final del `<style>` de cada plantilla, sin tocar el marcado de las
secciones): encabezado con degradé base→primario, grano y filo ámbar
(en admin suma el kicker "Panel de administración" a la derecha); tira
de pestañas oscura con pestañas en condensada y la activa en acento;
títulos `h2` de sección como hitos (condensada + línea, sin el subrayado
de tinta); sub-pestañas en condensada tipo píldora; cabeceras de tabla en
tracking; **botón principal en acento con texto en condensada** (los
`.mini`, `.sec`, pestañas y el botón de ayuda quedan como estaban -- el
selector los excluye explícitamente). Versiones: Admin 0.26.02 → 0.27.01,
Plataforma 0.19.01 → 0.20.01.

**Parte 3 — secciones (Admin 0.27.02 / Plataforma 0.20.02).** Decisión
tomada al mirar las secciones con listas (Reportes, Trámites,
Notificaciones, Noticias, Beneficios, Empleadores, Sindicatos, Recibos
con alerta): **las tablas siguen siendo tablas**. El admin es una
herramienta de escritorio con datos densos y filtros por columna; pasar
esas filas a tarjetas del hilo (como en la app del trabajador) las haría
más largas y menos comparables. Lo que se unifica es el vocabulario, otra
vez solo con CSS: etiquetas de estado como píldoras (`.tag`, `.badge`,
`.chip-estado`), subtítulos de sección y de tarjeta como hitos (`.ct-secc`,
`.card h3`, `.rep-sub`), encabezado del modal de trámite/recibo con el
degradé + grano + filo ámbar y título en condensada, la caja de ayuda con
el mismo título, inputs de filtro como píldoras, y expediente/CUIL/cantidades
en monoespaciada. Los `<details>` de plataforma llevan el resumen en
condensada.

## Esquema "Hilo" en la app de Empresa + dos arreglos (2026-09-03, v0.27.04)

**Arreglo real encontrado de paso: `/app` y `/empresa` NO cargan
marca.css** (tienen su propio CSS), así que `var(--fuente-display)` era
inválida ahí y todos los títulos "en condensada" del esquema -- y los del
`.tram-box` de la Fase D anterior -- caían a system-ui sin que nada
fallara. Ahora las dos plantillas declaran el `@font-face` de Barlow
Condensed y las tres variables de fuente (`--fuente`, `--fuente-num`,
`--fuente-display`) al inicio de su `:root`. Lección: una variable CSS
inexistente no rompe nada visible, hay que verificar la fuente computada.

**Arreglo menor pedido por Sd**: en la portada del trabajador, una noticia
sin imagen quedaba desalineada respecto de las que sí tienen; ahora lleva
un ícono genérico (`.miniatura-ico`, mismo tamaño que la miniatura, fondo
primario).

**Empresa, solo esquema (decisión de Sd: la pestaña Notificaciones se
queda dentro de `/empresa`, sin bandeja propia por ahora)**:
- Portada: títulos de acceso en condensada, kicker "Panel de empleador",
  modal de perfil con el encabezado del esquema (kicker con el nombre del
  sindicato, título en condensada, etiquetas en mayúsculas, botón en
  condensada).
- Panel: encabezado con degradé + grano + filo ámbar; Notificaciones como
  hilo (hito por día, burbuja con avatar de iniciales; el toggle
  `toggleNotificacionEmpresa` no cambia porque conserva las clases
  `notif-item`/`no-leida`/`expandido`); inicio de Trámites espejo del
  trabajador con nombres propios (`tx-*`, `renderTramitesTrx`): "Necesita
  tu atención" (sin último mensaje, porque el resumen de empresa no lo
  trae -- muestra "tu sindicato actualizó este trámite"), accesos grandes,
  buscador plegado detrás de `#trx-buscar-toggle`, chips por estado y barra
  de progreso. El tinte de marca en las filas (`.tramx-item`) se conserva:
  un trámite de empresa se sigue distinguiendo a simple vista.

## Entornos separados, Etapa 0 (2026-09-03)

Plan completo en `PLAN_ENTORNOS.md` (seis preguntas cerradas con Sd:
servicio actual pasa a seguir la rama `demo`, se crea Pruebas sobre
`main`, traspaso de la operación a dos devs en cuatro semanas). Lo que
entró en el código en esta etapa:

- **`entorno.py` + `templates/_entorno.html`**: `ENTORNO` se lee una vez al
  importar y se inyecta como global de Jinja (`entorno`,
  `distintivo_entorno`), sin tocar cada `TemplateResponse`. El include va
  justo después del `<body>` de las 18 plantillas. El distintivo es una
  píldora ámbar fija abajo a la izquierda, `pointer-events:none` (no
  interfiere con la UI ni con los robots E2E), y muestra la versión de la
  app cuando la página la tiene en contexto. **Solo en `local` y
  `pruebas`**; en `demo`/`prod` nada, y sin la variable tampoco: el default
  silencioso es deliberado para que el deploy de esta feature al servicio
  actual no cambie lo que ven los sindicatos. Un valor desconocido se
  trata como vacío (un typo no puede pintar un distintivo raro en la
  demo). Fila "Entorno" en el "Acerca de" de admin, plataforma y portada
  del trabajador, solo si está definido.
- **`promover_demo.py`**: exige árbol limpio, trae `origin/main` y
  `origin/demo`, lista los commits que van a la demo, hace `pg_dump` de la
  base de demo (`DEMO_DATABASE_URL` del `.env`; `pg_dump` local o el del
  Docker de desarrollo), mergea, etiqueta `demo-AAAA-MM-DD-vX.Y.Z` con la
  versión de `version.py` del commit promovido, y pushea rama + tag.
  `--solo-pr` imprime el link del PR en vez de mergear (para cuando las
  reglas de rama exijan aprobación). Sin `DEMO_DATABASE_URL` aborta salvo
  `--sin-backup`: nadie promueve sin copia por accidente.
- **Seed de AEFIP apagado**: `db.init_db()` ya no llama a
  `cargar_seed_si_vacio()`. El hallazgo pendiente desde 2026-08 (sindicato
  fantasma id=1 en toda base creada desde cero) era exactamente el caso de
  la base nueva de Pruebas. La función queda para uso explícito.
- `DESPLIEGUE_RENDER.md` reescrito para dos servicios (Pre-Deploy Command,
  variables por entorno, promoción, rollback, regenerar Pruebas, backup
  manual). `backups/` en `.gitignore`.
- Versiones 0.28.01 / 0.28.01 / 0.21.01 (funcionalidad nueva → sube el
  minor y el patch vuelve a 01).

## Entornos separados: Pruebas y Demo (2026-09-03)

Etapas 0 y 1 de `PLAN_ENTORNOS.md`, completas el mismo día. El resultado
operativo está en `FLUJO.md`; acá va lo que se aprendió haciéndolo.

**Lo que se montó**: el servicio original pasó a seguir la rama `demo`
(conserva su URL, `mitrabajo.onrender.com`) y se creó `mitrabajo-pruebas`
siguiendo `main`, con su propio Postgres. Alembic corre en el Pre-Deploy de
los dos. Un push a `main` llega a Pruebas en ~90 s medidos y la demo no se
entera; se verificó comparando un archivo estático servido por cada uno
(200 en Pruebas, 404 en demo). El ciclo completo se estrenó tres veces.

**La marca de la plataforma vivía SOLO en la base de demo.** El logo y los
colores de Colm3na se cargan a mano desde `/plataforma` (patrón "Opción B",
bytes en la base) y ningún script los reponía: Pruebas nació con el
placeholder `static/logo_mitrabajo.svg` -- el maletín gris original del
proyecto, de agosto -- y a Producción le iba a pasar igual. Se bajó el arte
de la demo a `static/marca/` (versionado) y `cargar_marca_plataforma.py` lo
siembra. Los colores tampoco eran los defaults: `#0a1421 / #a0030b /
#7776a7`. Lección que excede al logo: **hay configuración que solo existe
como filas en una base**, y conviene barrer `ConfiguracionPlataforma` entera
con esa pregunta antes de armar Producción.

**pg_dump no puede volcar un servidor más nuevo que él.** Las bases de
Render son Postgres 18 y el contenedor de desarrollo es pg16: el dump aborta
con "server version mismatch" a mitad de la operación. Apareció al clonar
demo → Pruebas y `promover_demo.py` tenía exactamente el mismo bug, latente:
la primera promoción real se habría abortado sin mergear. Por eso la lógica
quedó en `pg_cliente.py`, compartida por los dos scripts, y usa la imagen
oficial `postgres:<version>` de Docker cuando el cliente local no alcanza
(Render sube de versión por su cuenta; exigir el cliente justo instalado en
cada PC no era sostenible).

**El clonado demo → Pruebas no se puede invertir.** `clonar_demo_a_pruebas.py`
existe para la carga inicial, no como rutina: lo normal es regenerar Pruebas
con los lotes, que no dependen de que otra base esté sana. Escribir un dump
sobre la demo sería el peor accidente posible del proyecto, así que hay tres
guardas que no se saltean con ningún flag (el destino tiene que decir
"pruebas" en su URL, el origen no, y las dos tienen que ser distintas) más
un `--si-borrar-pruebas` explícito. Probadas todas, incluido el caso de las
variables invertidas en el `.env`. Al clonar, se verificó que la extensión
`pgvector` sobrevive al `--clean` (si no, el RAG quedaría roto en silencio).

**La base de demo se cayó sola**: el plan free de Postgres en Render vence a
los 30 días. El síntoma fue `E-INTERNO-00` en todas las rutas con el
servicio web vivo (`/static/` respondía 200) y `SSL connection has been
closed unexpectedly` al conectar por fuera. No era autenticación ni DNS. Se
resolvió pasando la base a plan pago.

**El sello de `/static/` faltaba en `marca.css`, y eso rompió el modal de
noticias en producción.** Ver la sección propia más abajo.

## El modal de noticias que se rompió por caché (2026-09-03)

Noticias y Beneficios eran los dos últimos modales con la estética vieja
(`.modal-hoja`, la hoja oscura pegada al borde inferior, fotos en
miniaturas de 70px). Se pasaron al patrón claro con encabezado de marca que
ya tenían Notificaciones y Perfil. Verificado en local y en Pruebas, se
promovió a la demo... y en el teléfono se veía roto: encabezado sin fondo,
título blanco invisible, kicker "en el aire" y fotos gigantes.

**La causa no era el modal: era la caché.** `/static/` sale con
`Cache-Control: public, max-age=3600` y los 8 templates referenciaban
`marca.css` SIN sello `?v=`, contra lo que el propio CLAUDE.md decía que
había que hacer. Después del deploy, un navegador que ya había visitado la
app servía el **HTML nuevo con la hoja vieja**: las clases `.modal-articulo`
no existían todavía ahí, así que no había ni fondo ni tamaños. En desktop se
veía bien solo porque ahí el CSS no estaba cacheado. El arreglo es
`main._sello_static()`, un global de Jinja con mtime+tamaño del archivo --
sale del archivo y no de `version.py`, así cambia aunque alguien toque el
CSS sin subir la versión, y en desarrollo se refresca sin reiniciar.

**Un segundo defecto, propio del modal nuevo**: `.modal-articulo-enc` copió
el degradé de `.modal-notif-enc` pero NO su capa de `background` sólido. El
original tiene dos capas por una razón: si el `background-image` no se pinta
(`color-mix` sin soporte, o el repaint del sticky en algunos navegadores
mobile), sin color sólido el encabezado queda transparente. Regla: **el
color sólido va siempre además del degradé, nunca solo el degradé.**

**Sobre cómo se verifica**: las capturas del navegador emulado no
reprodujeron nada de esto, porque ahí el CSS nunca estuvo cacheado. Lo que
sí lo detectó fue medir el estilo computado (`backgroundColor` pasó de
`rgba(0, 0, 0, 0)` a `rgb(15, 27, 45)`, y la foto de 307px a 246px). Para un
bug de CSS, medir vale más que mirar.

Detalle menor: `trabajador.html` no carga `marca.css` (tiene su propio CSS),
así que las reglas del modal están duplicadas en los dos lados con un
comentario cruzado. Si se tocan en uno, hay que tocarlas en el otro o la
noticia se ve distinta según se abra desde la portada o desde Novedades.

## Credencial: QR efímero de 10 minutos y retrato bajo la filigrana (2026-09-05)

Dos cambios sobre la misma pantalla (`/app`, pestaña Credencial), pedidos
juntos: que la credencial no se pueda "prestar" con una captura de pantalla,
y que el retrato del afiliado esté en la tarjeta como marca de agua.

### El QR vence a los 10 minutos

Antes el QR encodeaba `/v/{token}` con el token permanente del trabajador.
Era estable: una foto del QR servía para siempre y desde cualquier teléfono,
así que alcanzaba con mandarla por mensaje para que otro se hiciera pasar por
el afiliado en un control. Ahora la URL lleva además `k`, un código firmado
con vencimiento (`qr.codigo_efimero` / `qr.verificar_codigo_efimero`).

Decisiones:

- **Firmado, no guardado.** El código es `{vencimiento}.{hmac(SESSION_SECRET,
  token.vencimiento)[:16]}`. El servidor lo revalida recalculando la firma:
  no hace falta tabla de códigos vivos ni limpieza de vencidos, y un reinicio
  de Render no invalida ninguna credencial. La firma cubre el vencimiento, así
  que correrlo a futuro no sirve (hay test).
- **Diez minutos** (`qr.TTL_QR_SEGUNDOS`). Alcanza para mostrar la credencial
  en una guardia o en la puerta de una obra; es poco para que la captura le
  sirva a otro.
- **Sin `k` tampoco verifica.** El link pelado `/v/{token}` ahora cae en el
  estado "código vencido". Si siguiera funcionando, copiar la URL del QR una
  sola vez daría un pase permanente — que es exactamente el agujero que se
  venía a cerrar. Esto CAMBIA el comportamiento de `/v/{token}`: los tests de
  `test_qr_credencial.py` que verificaban con el link pelado se actualizaron
  para emitir un código vigente.
- **El token permanente sigue siendo lo único que identifica.** `k` no aporta
  ningún dato: solo habilita o no la página. Los query params `n`/`c`/`num`
  siguen siendo respaldo legible sin conexión y el servidor los sigue
  ignorando (test de siempre).
- La página pública distingue ahora tres estados: válida, **código vencido**
  (con la explicación de por qué y qué hacer) y no encontrada.

En la app, `/api/credencial/qr` emite uno nuevo y el JS de `trabajador.html`
lo pide 20 segundos antes de cada vencimiento, más al volver a la pestaña.
Se renueva **solo con la credencial a la vista** (pestaña activa y documento
visible): desde otra pestaña de la app no hace falta un QR fresco, y cada
llamada renovaría además la sesión por inactividad, que se cuenta desde el
último uso real. Debajo del QR hay un contador ("Se renueva en 9:59") para que
el afiliado entienda que lo que ve es momentáneo. Sin conexión no se borra el
QR en pantalla: puede seguir siendo válido hasta su vencimiento.

### El retrato va debajo de la filigrana

La foto de perfil (la misma de `/perfil-foto/{cuil}`, no una nueva) se pinta
centrada en la tarjeta, en círculo, desaturada y al 30% de opacidad, con una
máscara radial que difumina el borde. **La filigrana pasa por encima**, que es
el punto: igual que el guilloche sobre el retrato de un billete, el entramado
queda impreso sobre la cara y un recorte de la foto no se puede reusar limpio.

El apilado son tres capas en `.cred` (`position:relative`): `.cred-retrato`
(z-index 0) → `.cred-fondo` con la filigrana (z-index 1) → contenido (z-index
2). La filigrana va con `mix-blend-mode:multiply` para que sus líneas oscurezcan
sobre la foto sin ensuciar el blanco del resto de la tarjeta.

Valores calibrados mirando la credencial renderizada, no a ojo en el código:
`saturate(.38)` — se pidió baja saturación, no blanco y negro, y con `.15` la
foto quedaba gris muerta — y opacidad `.30`, que deja el CUIL y el DNI
perfectamente legibles por encima. Si el afiliado no cargó foto, la tarjeta
queda como estaba (la filigrana sola).

## Asistente del Panel Sindical (2026-09-05)

Pedido de Sd: un bot dentro del Panel Sindical, limitado a los datos y
funciones del panel, que entienda lenguaje natural ("quiero las
notificaciones no leídas de la sucursal Rosario"), aplique los filtros para
que el tablero cambie y el explorador muestre los casos, y conteste
resumido. Las decisiones vigentes viven en la ficha rectora
`docs/ASISTENTE_PANEL.md` (contrato, prompt, privacidad, filtro por
afiliado, medición). Acá, lo que se aprendió construyéndolo, en 7 bloques
y un día, sobre la rama `feature/asistente-panel`.

- **No es RAG ni el bot del convenio del trabajador**: no lee documentos,
  no usa embeddings; solo la API de Anthropic (`claude-sonnet-5`, esfuerzo
  bajo). Por eso se llama "Asistente del Panel" y nunca "bot": en el
  dashboard "Consultas al bot" ya significa otra cosa.
- **La pieza clave ya existía**: el estado de filtros del panel vive en la
  query string con un vocabulario cerrado validado por
  `dashboard.parsear_filtros`. El modelo traduce la pregunta a ese estado
  con una herramienta estricta (`fijar_filtros`, siempre el estado
  completo, nunca un delta), el servidor valida con la MISMA función que
  usa el JS, calcula los agregados reales y el modelo redacta una o dos
  frases. Nunca ve filas ni genera SQL; al modelo llegan nombres de
  seccionales y empresas, la pregunta tal cual y totales.
- **Filtro por afiliado en el panel**: nació de este pedido ("las
  notificaciones del afiliado Galmarini"). Tres reglas que costaron
  decidir: de los recibos cuentan SOLO los que la persona envió al
  sindicato, también en los totales (si no, el KPI revela lo que la fila
  esconde); las consultas al bot del convenio quedan afuera (son anónimas
  a propósito, y el KPI da None, no 0); el padrón nunca viaja al modelo:
  el servidor resuelve el nombre o CUIL, y los homónimos se eligen en el
  cajón con un clic, sin volver al modelo.
- **Bugs y hallazgos reales, por orden de aparición**:
  1. `dashboard.js` se referenciaba con `?v={{ version }}` y no con
     `sello_static`: el navegador servía el JS viejo hasta una hora
     después de cada cambio. Es exactamente la regla de CLAUDE.md sobre
     `/static/`; se notó porque el buscador nuevo "no respondía".
  2. Con dos strings vacíos consecutivos en la herramienta (`tema` y
     `persona`), Sonnet 5 emitió basura de su propio formato de llamada
     (`</antml_parameter>\n<parameter name="persona">`) y el servidor
     salió a buscar a esa "persona" tres veces. Los textos opcionales
     pasaron a `null` y `asistente._texto_limpio()` descarta lo que huela
     a etiqueta de herramienta. Hay un test que reproduce el caso.
  3. El modelo se negaba a buscar por CUIL ("primero necesito identificar
     a esa persona") hasta que el prompt dijo, con todas las letras, que
     un CUIL va en `persona` igual que un nombre.
  4. `load_dotenv()` sin ruta busca el `.env` desde la carpeta del script
     que lo llama: un script de prueba fuera del repo no cargaba la clave
     y la API devolvía 401 "invalid x-api-key".
- **Medición** (`probar_asistente.py`, 25 frases): 25/25 tanto con
  esfuerzo bajo como sin thinking; mediana 6,8 s, máximo 8,8 s contra
  19,1 s sin thinking; US$ 0,0065 por pregunta. Queda esfuerzo bajo. Los
  25 segundos de la primera prueba de humo fueron un arranque en frío.
- **Pendiente al cerrar la rama**: correr la migración `b7c3d9e1f204`
  contra un Postgres real (Docker estaba apagado; se validó en modo
  offline), probar el dictado en Chrome con micrófono, y decidir si con el
  panel en "Hoy" el asistente amplía solo el período cuando la pregunta no
  lo menciona.

## Landing de entornos: /entornos (2026-09-07)

Pedido de Sd: con Pruebas y Demo idénticas a la vista es fácil entrar al
login equivocado en una presentación. Una página interna con los 8 accesos
(Trabajador, Sindicato, Empresa y Plataforma, en cada entorno), íconos
grandes, los dos entornos distinguidos de forma inconfundible y la versión
que corre en cada uno. URL: `mitrabajo-pruebas.onrender.com/entornos`.

- **Solo existe donde se muestra el distintivo** (`entorno.MUESTRA_DISTINTIVO`,
  local/pruebas): en la demo la ruta responde 404 aunque el código llegue
  promovido. Es una herramienta del equipo: no se enlaza desde ningún lado
  y lleva `noindex`. El chequeo se hace por request, no al importar, para
  poder simular la demo en el test.
- **Los colores son fijos y no se comparten con nada de la suite**: el ámbar
  de Pruebas es exactamente el del distintivo de `_entorno.html` (así el
  acceso y la pantalla que abre se reconocen iguales) y lleva rayas de obra
  en la franja superior; la demo va en verde agua, lisa, con escudo, porque
  es la que "no se rompe". Fondo, panal y grano son los de los logins
  ("colmena nocturna"). Cuatro íconos de línea distintos, uno por rol.
- **La versión sale de cada entorno, no de este servidor**: `/api/version`
  (nuevo, público, `Access-Control-Allow-Origin: *`, `no-store`) devuelve
  las tres versiones de `version.py` + `FECHA_VERSION` + entorno, y el JS
  de la landing se lo pide a los dos hosts (`entorno.URLS`). Las del propio
  servicio vienen prellenadas en el HTML. Hasta la próxima promoción la
  demo no publica el endpoint y esos chips dicen "sin dato": el HTML de
  otro origen no se puede leer desde el navegador y el "Acerca de" está
  detrás del login, por eso hizo falta el endpoint y no un scraping.
- **Empresa no tiene versión propia** en `version.py` (solo Trabajador,
  Admin y Plataforma) y la landing lo dice en lugar de inventarle un número.
- Test: `test_entornos.py`. Versión: Plataforma 0.21.02 → 0.22.01 (se tomó
  como funcionalidad nueva de la app de plataforma, por ser una herramienta
  transversal de administración; Sd puede reasignarlo).

## Recursos en la landing: /entornos#recursos (2026-09-07)

Pedido de Sd: los documentos del proyecto (planes en HTML exportados de
Claude, videos, capturas, enlaces) estaban repartidos entre el celular, la
nube y la PC, y eso no escala. La landing de entornos, que ya era el punto
de entrada del equipo, suma debajo un título **Recursos** con la
documentación catalogada: miniatura, título, descripción de una línea,
fecha y tipo, de la más nueva a la más vieja, y un formulario para subir
un archivo (o pegar un enlace) desde ahí mismo. Módulo `recursos.py`,
rutas `/recursos/*` en main.py, tabla `Recurso` en db.py, plantilla
`entornos.html`.

- **Dos orígenes, una lista.** Los documentos que tienen que viajar con el
  código van versionados en `recursos/` (archivo + miniatura JPG 640x400)
  y se declaran en `recursos.SEMILLA` con clave, título, descripción,
  fecha y ancla: no se siembran, no se pierden al regenerar o clonar la
  base y se cambian con un commit. Lo demás se sube desde la landing y va
  a la base como bytes (tabla `Recurso`, migración `9c4e2f7a1b3d`), igual
  que logos y adjuntos: en Render no hay disco persistente. El catálogo los
  mezcla ordenados por `fecha` (la del documento, no la de subida) y, a
  igual fecha, lo subido último primero. Los primeros dos son el **Plan
  Maestro Colm3na** (7 sep) y el **Plan de implementación en el
  sindicato** (4 sep, se abre en `#estrategia`): son los artifacts
  publicados desde Claude Code, guardados tal cual se exportan (el
  `window.claude` de la página compartida no existe acá y el propio
  documento cae solo a "guardado solo en este navegador"). Las miniaturas
  se hicieron con una captura de Playwright a 1280x800 reducida a 640x400.
- **Pase por dispositivo, no sesión.** Estos archivos son documentación
  interna (modelo económico, plan de cuentas) en un host público, así que
  abrir, subir y quitar exigen el pase que deja el PIN de la landing (ver
  "PIN de la landing", más abajo): cookie `pase_entornos` (`vence.firma`,
  HMAC con `SESSION_SECRET`, 30 días, `SameSite=Lax` para que un POST desde
  otro sitio no la mande). No entra en `COOKIES_POR_ROL`: no se renueva por
  actividad ni vence a los 15 minutos porque no abre ningún panel. Una
  sesión de plataforma vigente también sirve. Sin pase, un clic sobre un
  recurso vuelve a la landing, que muestra la puerta del PIN (redirección
  solo si es navegación de página, `_es_navegacion_de_pagina`; un fetch
  recibe 403). La primera versión pedía la clave de plataforma solo para
  los recursos y dejaba el resto de la landing abierta; el PIN la
  reemplazó el mismo día.
- **Miniatura en el navegador.** Al elegir un archivo, el JS de la landing
  prellena título (del nombre) y fecha (`lastModified`) y arma la
  miniatura en un canvas de 640x400 con recorte "cover": para imágenes,
  la imagen; para videos, el fotograma del segundo 1 (o el 10 % de la
  duración). Viaja como `miniatura` en el mismo POST multipart. Para PDF,
  HTML y el resto no hay cómo rasterizar en el navegador sin librerías y
  en Render no hay Chromium: quien sube puede adjuntar una captura, y si
  no, la tarjeta dibuja una portada sobre el fondo de marca con el ícono
  del tipo y el host del enlace o la extensión del archivo (el título ya
  va debajo; repetirlo era ruido). El alta va por fetch para mostrar el error al lado del
  botón sin perder lo escrito (el servidor devuelve JSON con `ir` cuando
  no es navegación de página, y redirige al `<form>` sin JS); la URL de
  vuelta lleva `&n={id}` para que dos altas seguidas no queden en la misma
  URL con solo el ancla distinta (eso no recarga).
- **Servir desde la base con `Range`.** `_bytes_con_rango` responde 206 a
  un rango simple, que es lo que manda el reproductor del navegador para
  adelantar un video o un audio; sin eso se reproduce pero no se puede
  saltar. Los archivos del repositorio van por `FileResponse`, que ya lo
  hace. Las páginas se sirven siempre `text/html; charset=utf-8`. Tope de
  subida `recursos.TAMANIO_MAX` (30 MB); miniatura hasta 2 MB y solo
  imagen.
- **La lista no carga los bytes** (`db.listar_recursos` selecciona
  columnas): un video de 13 MB no tiene que pasar por memoria para dibujar
  su tarjeta. `clonar_demo_a_pruebas.py` excluye la tabla `recurso` del
  dump para que la clonación no pise el catálogo de Pruebas (la demo no
  tiene nada ahí: la landing no existe en la demo, y sus rutas tampoco).
- **Estilo.** Misma colmena nocturna de la landing; la sección es neutra
  (blanco sobre el fondo de marca) a propósito, porque el ámbar y el verde
  agua identifican a los entornos y no se comparten. Íconos de línea por
  tipo (página, PDF, imagen, video, audio, enlace, archivo), chip de tipo
  sobre la miniatura, candado sobre las tarjetas cuando no hay pase.
- Tests: `test_recursos.py` (catálogo y orden, pase y sesión de
  plataforma, alta con miniatura y ancla, enlace, rangos, validaciones,
  404 en la demo). Versión: Plataforma 0.22.01 → 0.23.01.

## PIN de la landing: /entornos detrás de un código (2026-09-07)

Pedido de Sd: "una mínima seguridad a la landing", ocho dígitos alcanzan
por ahora. Sin el pase, `GET /entornos` devuelve `entornos_pin.html`: la
misma colmena nocturna reducida a un campo numérico, y nada de la landing
real viaja en ese HTML (ni los hosts de los entornos ni un solo `/recursos/`).
`POST /entornos/pin` compara solo los dígitos de lo tecleado
(`entorno.verificar_pin`, `compare_digest`) contra `entorno.PIN_LANDING`,
que sale de la variable `PIN_ENTORNOS` con default `09211999`, y deja la
cookie `pase_entornos` de 30 días (`recursos.crear_pase`); es el mismo pase
que exigen los recursos y sus miniaturas. Una sesión de plataforma vigente
entra sin PIN.

- **Cinco fallos seguidos desde una IP hacen esperar un minuto**
  (`_intentos_pin` en main.py, en memoria del proceso; la IP sale de
  `X-Forwarded-For`, que es lo que pone Render). No es un cerrojo serio (se
  reinicia con cada deploy y hay un solo proceso), pero vuelve inútil el
  tanteo a mano y le da sentido a un PIN corto. Aviso `espera` en la puerta.
- **Cambiar el PIN no corta los pases ya emitidos**: van firmados con
  `SESSION_SECRET`, no con el PIN. Para invalidarlos, cambiar ese secreto
  (que además desloguea a todos, como siempre).
- `/api/version` sigue público: la landing de Pruebas se lo pide a la demo
  desde el navegador y no cuenta nada que el "Acerca de" no muestre.
- Tests: `test_entornos.py` (puerta, PIN con guiones, espera tras cinco
  fallos, 404 en la demo) y `test_recursos.py` (todo exige el pase, incluida
  la miniatura). Versión: Plataforma 0.23.01 → 0.23.02.

## PIN de la landing (2026-09-07)

Pedido de Sd: una seguridad mínima para `/entornos`. Sin pase, la ruta
devuelve solo la puerta (`entornos_pin.html`): un campo numérico en la
misma colmena nocturna, sin un solo host ni `/recursos/` en el HTML.
`POST /entornos/pin` compara los dígitos contra `entorno.PIN_LANDING`
(variable `PIN_ENTORNOS`, default `09211999`) en tiempo constante y deja
el mismo pase de 30 días que ya usaban los recursos (cookie
`pase_entornos`). El PIN reemplazó a la clave de plataforma que pedía solo
la sección Recursos: una única puerta para toda la página, miniaturas
incluidas. Cinco fallos seguidos desde una IP (`X-Forwarded-For` en
Render) hacen esperar un minuto, en memoria del proceso: no es un cerrojo
serio, pero vuelve inútil el tanteo a mano. Cambiar el PIN no invalida los
pases ya emitidos; para cortarlos hay que cambiar `SESSION_SECRET`. Una
sesión de plataforma vigente entra sin PIN. Tests en `test_entornos.py` y
`test_recursos.py`. Versión: Plataforma 0.23.01 → 0.23.02.

## Documentación técnica generada del código (2026-09-07)

Pedido de Sd: el artifact «Mi Trabajo — Documentación técnica» del 14 de
agosto (v0.03) servía pero estaba viejo, y quería los gráficos con la
estética actual. Se reemplazó por una página generada desde el código,
para que no vuelva a quedar desactualizada por escribirla a mano.

- **Tres scripts en `docs/generador/`.** `extraer.py` lee con `ast` los
  modelos de `db.py` (tablas, columnas, FK, índices, JSON, bytes, vector),
  las revisiones de `migrations/versions/` (id, padre, fecha, título,
  tablas creadas) y las rutas de `main.py` (método, path, docstring), y deja
  `datos.json`. `diagramas.py` dibuja los SVG inline (vista general, flujo
  del recibo, multi-sindicato, RAG, Asistente, entornos, DER por áreas,
  tira de migraciones, roles). `generar.py` arma
  `recursos/documentacion-tecnica.html` con `contenido.py` (las
  descripciones que no salen solas del código: qué es cada tabla, qué hace
  cada ruta y con qué rol, módulos, scripts, plantillas) y `estilos.css`.
  Regenerar: `python docs/generador/extraer.py && python
  docs/generador/generar.py`; después actualizar `FECHA_DOC` y `COMMIT` en
  `generar.py`, y la miniatura si cambió la portada.
- **Misma familia visual que los planes** (Plan Maestro, Implementación):
  encabezado oscuro con panal, pestañas pegadas, panel lateral con índice,
  Barlow Condensed y Barlow, claro y oscuro. Los diagramas son SVG a mano
  con `currentColor` y tres acentos con significado: miel para lo que
  cruza a la IA, agua para la frontera del tenant, verde para persistencia.
  El DER agrupa las 41 tablas por área del código y resume las 25 FK a
  `sindicato` en un hexágono en vez de dibujar 25 líneas convergentes; las
  relaciones por valor (CUIL, CUIT, `formula.target`) van punteadas.
- **Cuatro pestañas**: Funcionalidades (los cuatro roles con sus pestañas,
  módulos, transversal, qué cambió desde agosto), Arquitectura (stack,
  vista general, flujo del recibo, auth, multi-sindicato, los tres modelos
  de IA, RAG, Asistente, entornos, decisiones vigentes), Componentes
  (módulos, scripts, las 172 rutas agrupadas y plegables, plantillas,
  estáticos, tests, docs) y Modelo de datos (DER, relaciones por valor,
  las 41 tablas columna por columna, las 49 migraciones con tira de tiempo,
  la capa de datos).
- Publicada sobre el mismo artifact de agosto (misma URL) y catalogada en
  Recursos como `documentacion-tecnica` con miniatura de la portada.
- **Lo que el relevamiento encontró desactualizado** y queda para
  corregir aparte: `README.md` describe la PoC sin base de datos; los
  docstrings de `db.py`, `main.py` y `auth.py` hablan de SQLite, de tres
  roles y de sesiones en memoria; CLAUDE.md dice «12 secciones» en `/admin`
  (son 15) y nombra un solo modelo de IA (son tres); `pytest` no está en
  ningún requirements; la tarjeta Capacitación de la portada dice
  «Próximamente» con la pestaña ya llena.

## Enlaces directos a un recurso, con solo el PIN (2026-09-07)

Sd quería abrir la documentación desde la landing con el PIN y nada más
(los enlaces a claude.ai piden sesión de Claude). Los recursos ya se servían
así, pero un enlace directo a `/recursos/<ref>/archivo` sin pase caía en la
puerta del PIN y, después del PIN, en la landing: había que volver a buscar
el documento. Ahora la puerta se acuerda del destino.

- `_exigir_pase` redirige a `/entornos?siguiente=<path>` cuando la
  navegación es un GET; un POST sin pase (subir, quitar) sigue yendo a la
  landing a secas porque no se puede reanudar. La puerta lleva el destino
  en un campo oculto, lo conserva si el PIN falla y `POST /entornos/pin`
  redirige ahí con el pase puesto.
- `_siguiente_seguro`: solo paths que empiecen con `/recursos/` (sin
  esquema, host ni `//`), para que la puerta no sirva de redirección
  abierta hacia otro sitio. Cualquier otro destino equivale a "sin destino".
- El `#fragmento` (p. ej. `#estrategia`) no viaja al servidor, así que se
  pierde en la vuelta si se entra por enlace directo sin pase; con pase el
  enlace abre directo y el fragmento sí funciona.
- Plataforma 0.23.03.

## Documentación puesta al día (2026-09-07)

Al generar la documentación técnica desde el código quedó a la vista lo que
la documentación escrita a mano ya no contaba. Sd pidió corregirla. Qué se
hizo, archivo por archivo:

- **`README.md`**, reescrito entero. Describía la prueba de concepto de
  agosto (sin base de datos, `data/reportes.json`, un túnel de Cloudflare
  para la demo, checklist del día de la demo). Ahora cuenta la plataforma
  actual: los cuatro roles, el stack, cómo correrla en la PC con el
  Postgres de Docker, cómo correr los tests (un archivo por proceso), los
  tres entornos y el mapa del repo y de la documentación. Sin los accesos
  de la demo (siguen en CLAUDE.md, un solo lugar).
- **Docstrings de `db.py`, `main.py` y `auth.py`**. Decían "SQLite", "tres
  roles" y "sesiones en memoria para la PoC". Ahora: motor dual con Alembic,
  las áreas de tablas, la convención de bytes en la base; los grupos de
  rutas por actor con puntero a la documentación generada para el listado
  completo; los cuatro roles con su cookie, PBKDF2 y sesiones firmadas sin
  estado en el servidor, vencimiento por inactividad.
- **`CLAUDE.md`**: el panel de `/admin` tiene 15 entradas, no 12 (se
  listan); la IA son tres modelos con un uso cada uno, no uno; el Asistente
  figura mergeado (decía "pendiente de mergear" y "mergeado" en el mismo
  punto); "Estado actual" al 2026-09-07 con el punto 20 (landing con PIN,
  Recursos y documentación generada).
- **`requirements-dev.txt`**: `pytest==9.1.1`. No estaba en ningún
  requirements aunque toda la suite lo usa (y los `test_*.py` lo importan
  en su `__main__`).
- **Tarjeta Capacitación de la portada del trabajador**: decía
  «Próximamente» desde antes del SPRINT_REFORMA, con la pestaña ya llena
  con la guía del recibo nuevo. Ahora dice «Entendé tu nuevo recibo», como
  las demás tarjetas describen lo que hay adentro. Trabajador 0.29.02.
- **`ESTADO_DEL_PROYECTO.md`**: se conserva como documento histórico con
  un aviso arriba que lo declara congelado (agosto de 2026) y manda a
  CLAUDE.md "Estado actual", HISTORIAL.md y la documentación generada. No
  se reescribió: la fuente de verdad del estado es CLAUDE.md.
- **`docs/generador/generar.py`**: la fecha de la edición y el commit se
  toman solos (hoy y `git rev-parse --short HEAD`) en vez de editarse a
  mano, que era exactamente el mecanismo por el que la doc anterior quedó
  vieja. La miniatura se rehizo con la portada nueva.

Queda como estaba, a propósito: `SPRINT_REFORMA.md` (plan tal cual se
escribió; CLAUDE.md dice qué se hizo) y los planes (`PLAN_*.md`), que
documentan decisiones y no estado.

## Anexo Servicios Mensuales (2026-09-07)

Pedido de Sd: rehacer la evaluación de costos mensuales (Render, Postgres,
S3, API de Claude con 10.000 recibos, GitHub Team, Claude Team) contra los
precios vigentes de cada proveedor, recordar lo que faltaba y dejarlo como
anexo en el formato HTML de los planes. Las decisiones se tomaron de a una
(alcance, instancias, Postgres, S3, volumen de IA, asientos, faltantes,
moneda, formato, titularidad) y quedan en la pestaña "Supuestos".

- `recursos/anexo-servicios-mensuales.html` (+ miniatura), catalogado en
  `recursos.SEMILLA`. Cuatro pestañas: Resumen, Detalle por rubro, IA por
  uso, Supuestos y fuentes. Dos escenarios: arranque USD 1.031 (2 web
  Standard + worker Pro para el RAG, Postgres Pro con alta disponibilidad,
  Pruebas y Demo, 4 asientos) y tope USD 1.125 (5 instancias, correo Pro,
  Codespaces). La IA va a tope de contrato (10.000 recibos × USD 0,028).
- Lo que faltaba en la lista original: Pruebas y Demo, el tamaño de
  instancia que exige la indexación del convenio (~1 GB, Standard mínimo),
  S3 solo como backup (la app no lo usa), dominio, correo transaccional,
  monitoreo, la consola de la API aparte de los asientos de Claude Team,
  impuestos sobre servicios del exterior.
- Hallazgos de precios: Render pasó a tarifa plana por workspace (USD 25)
  en abril de 2026, ya no USD 19 por usuario como decía PLAN_ENTORNOS; el
  Pro-4gb de Postgres figura a USD 55 en una fuente y 97 en otra (se
  confirma al contratar); GitHub muestra "USD 4 los primeros 12 meses".
- El Anexo Interno de la landing (subido a la base) se reemplazó por una
  copia con un panel "Resumen" que enlaza a este anexo, un renglón GitHub
  Team en su tabla de costos y los valores precargados (total 1.031, sigue
  editable y guardado en el navegador).
- Este documento se armó con `scratchpad/anexo/armar.py` (fuera del repo):
  los montos se calculan de una lista de rubros, no a mano. Para rehacerlo
  con precios nuevos conviene volver a partir de esa lista.

## Áreas, permisos granulares y ruteo de trámites — Áreas V2 (2026-09-11)

Rama `areas-permisos-v2`. Plan previo en `SPRINT_AREAS_V2.md` (decisiones
N1–N11, escritas antes de tocar código y no actualizadas retroactivamente).
Siete fases, seis migraciones, 149 tests nuevos en 10 archivos.

### Por qué se portó en vez de mergear

La primera tanda (`areas-permisos`, agosto) estaba terminada y probada pero
había quedado **126 commits detrás de `main`**: 0.14.20 del 22-ago contra
0.29.x del 07-sep, con RAG del convenio, Asistente, Panel Sindical, PWA,
validaciones de trámites y la landing de entornos en el medio.

No se estimó, se midió: el merge daba **8 archivos en conflicto** (`db.py`
14 hunks, `main.py` 12, `templates/admin.html` 10) y dejaba **28 rutas
`/admin/*` sin clasificar** que el fail-closed de la Fase 2 habría
rechazado con un error inexplicable — todo `/admin/dashboard*`,
`/admin/convenio*`, `/admin/tramite-tipo/probar`. El BACKLOG anotaba "5
líneas de `PERMISOS_RUTAS` para RAG"; eran 28 rutas y tres secciones nuevas
del catálogo. Como además los requerimientos nuevos cambiaban el modelo de
`Area` (pasa a colgar de una seccional) y el ruteo de trámites, la Fase 0
es la primera tanda **reescrita sobre el código de hoy**, y recién después
entran las decisiones nuevas.

### La premisa que ordenó todo el sprint

"Los administradores de hoy conservan exactamente los accesos de hoy". No
es una nota al pie: es lo que decidió que `es_super_admin` naciera en
`True` para todos los `UsuarioSindicato` existentes (migración
`c1a7d40be913`), que la sección "Áreas y Usuarios" quedara **fuera** de
`SECCIONES` para que nadie pueda asignarla, y que `es_admin_seccional`
arranque en `False` — un sindicato centralizado ni se entera de que el rol
existe. Un sindicato que no configura nada no nota el cambio.

### Los dos ejes, y por qué el área cuelga de la seccional

El **área** dice QUÉ hace un usuario; la **seccional**, SOBRE QUIÉNES. En
la primera tanda `Area` colgaba del sindicato y los dos ejes eran
independientes; en V2 el área vive DENTRO de una seccional (`N2`), que es
lo que permite que cada delegación arme su estructura sin pisarle el nombre
a otra: puede haber una "Legales" por seccional y son áreas distintas. De
ahí sale la regla de coherencia que fuerzan las rutas: **un usuario y su
área tienen que ser de la misma seccional**. Si no, "Legales de Rosario"
con alcance Córdoba sería un usuario del que nadie sabe qué ve.

El alcance es un solo concepto (`db.alcance_seccional`) con tres valores:
`None` = todas, `{id}` = esa sola, `set()` = ninguna (defensivo, para el
usuario sin seccional). Se aplica **dentro de la consulta**, no filtrando
después: `areas_del_sindicato(sid, alcance)`,
`usuarios_del_sindicato(sid, alcance)`, `_recortar_tramites`. Filtrar
después es la forma de que un camino nuevo se olvide.

### `modulos.py` no es `permisos.py`

La distinción es la decisión central y se repite en el código porque cuesta
retenerla: `modulos.py` dice qué **contrató** el sindicato (lo decide
plataforma), `permisos.py` qué puede **tocar** cada usuario dentro de eso
(lo decide el Super Admin). Un módulo abre varias secciones — "recibos"
abre seis — así que el permiso se guarda por sección: si la unidad fuera el
módulo, no habría forma de decir "mirá los reportes pero no toques las
fórmulas", que es el caso que motivó todo esto.

El efectivo es `((área + agregados) - bloqueados) ∩ secciones_de_modulos`.
El bloqueo le gana al área **y** a un agregado individual: es el único
orden en que "bloqueado" significa algo. La intersección final con los
módulos es la red de seguridad — si plataforma apaga un módulo, los
permisos viejos dejan de valer solos, sin salir a limpiar filas.

En la UI eso se pintó como una tabla de **tres estados** con dos columnas
de checkbox (hereda / agregado / bloqueado) en vez de un checkbox simple:
con uno solo no se puede distinguir "no lo tiene porque el área no se lo
da" de "no lo tiene porque se lo bloquearon a él".

### Gateo fail-closed de las 73 rutas

`main.PERMISOS_RUTAS` mapea cada ruta `/admin/*` a su sección, y se resuelve
**dentro de `exigir_sindicato()`** usando `request.scope["route"].path` —
no en cada handler, que es donde se olvidan. Una ruta que nadie clasificó
**se rechaza**: el olvido se nota en la primera prueba en vez de filtrarse
en silencio. Las únicas exentas están en `RUTAS_ADMIN_SIN_PERMISO` (login,
salir, portada, panel, dashboard); las 22 rutas del dashboard entran por
`_exigir_dashboard`.

Medido después de la Fase 0b, para confirmar que el recorte era real y no
solo visual: el panel pesa **229,7 KB** para un Super Admin y **146,6 KB**
para un usuario de área, y de los 14 paneles solo 2 le llegan al usuario de
área. El dato importa porque el `{% if %}` en la plantilla no es cosmético
— lo que no se renderiza no viaja.

### Identidad: el operador del panel y el afiliado son la misma persona

`UsuarioSindicato` gana `cuil` (QUIÉN ES) separado de `usuario` (con lo que
INICIA SESIÓN). Si se guardara uno solo, habilitar mañana el login por mail
borraría la identidad de la persona.

`sincronizar_empleado(usuario_id)` hace tres cosas de una porque separarlas
es lo que las desincroniza: vincula por CUIL contra el padrón, prende
`Trabajador.es_empleado_sindicato`, y apaga la marca de la fila anterior
**solo si ningún otro usuario activo sigue apuntando ahí** — sin ese
chequeo, dar de baja a uno de dos empleados con el mismo CUIL (dos altas,
un typo) apagaba la marca del que sigue trabajando.
`sincronizar_por_cuil(sid, cuil)` es el camino inverso, porque las dos
altas pueden venir en cualquier orden.

Trabajar en el gremio **sin estar afiliado a él** es un caso real: el
vínculo queda en NULL y no es un error. La demo lo muestra a propósito
(Elena Vidal, Prensa, no está en el padrón).

### Ruteo de trámites y pase entre áreas

El formulario declara a qué área cae el trámite: mapa explícito
seccional→área (`DestinoTipoTramite`, decisión N6) y, para las seccionales
que nadie mapeó, un `area_destino_default_id` **obligatorio**. El default
es lo que evita que el mantenimiento del mapa se vuelva obligatorio: una
seccional nueva funciona igual. Sin él, dejaría trámites sin dueño y el
error sería silencioso — nadie los vería en ninguna bandeja.

Esto reemplazó a la decisión 2 del viejo sprint "Admin de Seccional"
(adhesión obligatoria a un área troncal vía `Area.area_madre_id`):
resuelve el mismo problema sin una vertical implícita que hay que
mantener.

El **pase** solo existe si el formulario lo declara (`permite_pase`) y solo
hacia la lista **cerrada** de `PaseTipoTramite`: el circuito queda diseñado
de antemano y es auditable. Si el formulario no lo declara, el área que
recibe el trámite solo puede contestarle al trabajador. El área que derivó
conserva **lectura** (`areas_que_vieron`) pero no escritura — por eso
`puede_ver_tramite` y `puede_responder_tramite` están partidos. Todos los
chequeos viven dentro de `pasar_tramite()` y no en la ruta, a propósito: es
una operación que cambia quién puede responder, y dejar la mitad de las
condiciones en el llamador es la forma de que un camino nuevo se olvide de
alguna. El movimiento va al chat nombrando **áreas, nunca personas**, misma
regla que las respuestas.

### Responder y cambiar el estado, un solo acto

Pedido textual del usuario: "en el chat del trabajador un solo acto está
reflejado dos veces". Se **borró** la ruta `/admin/tramite/{id}/estado` y el
estado pasó a ser un parámetro de la nota:
`agregar_nota_tramite(..., estado_nuevo="")` deja UN evento en el log, con
el cambio de estado adosado al detalle. Borrar la ruta (en vez de dejarla
"por compatibilidad") es lo que garantiza que no vuelva a haber dos
caminos.

### Bugs encontrados, y su causa real

- **`loop.parent` no existe en Jinja2** (es de Django). La plantilla
  *compilaba* y explotaba recién al renderizar: 11 archivos de test en rojo
  de golpe. Se arregló con `{% set gidx = loop.index %}`. La lección quedó
  en el commit: **compilar una plantilla no es probarla**.
- **`bool(activo)` sobre un checkbox**: `activo="no"` es truthy, así que
  desactivar un área la activaba. Se normaliza con
  `(activo or "").strip().lower() in ("1","true","on","si","sí")`.
- **Las guardas de JS había que EXTENDERLAS, no agregarlas.** Los bloques
  de Aprendizaje, Convenio y el polling de empresas ya estaban guardados
  por módulo; ahora el panel puede faltar además **por permiso**. Los
  cuatro chequean las dos cosas.
- **`.subtab-au` con colores inventados**: texto blanco sobre blanco, la
  sub-pestaña "Usuarios" se veía vacía. El mismo error que había cometido
  el sprint de agosto con los checkboxes. Se arregló copiando el patrón de
  tokens que el proyecto ya tiene.
- **El pase no llegaba al chat.** El log lo tenía, `tramite_detalle` lo
  devolvía, pero el filtro del lado del cliente solo dejaba pasar
  `'creado'` y `'cambio_estado'`. El requerimiento del usuario ("todas las
  derivaciones van al chat") quedaba incumplido y **ningún test de base lo
  podía atrapar**: el bug vivía en el renderizado. Se arregló en las tres
  plantillas (`admin.html`, `trabajador.html`, `empresa.html`) y se sumó un
  test **de plantilla**, que es la categoría que faltaba.
- **El 403 por permiso mostraba JSON crudo.** El primer arreglo redirigía
  todo 403 al panel, lo que rompía las respuestas de API. Se acotó con un
  marcador (`e.codigo = "sinpermiso"`) y, sobre todo, se reescribió el test
  alrededor del discriminador real: **navegación de página vs fetch**. El
  test original fallaba porque su sindicato de fixture no tiene módulos, así
  que su 403 también venía del gate de permisos.
- **El hilo se leía al revés dentro del mismo minuto.** Apareció recién al
  armar la demo: el sindicato contesta y deriva seguido — el caso normal —
  y las dos cosas caen en el mismo minuto, que es la granularidad con la
  que el chat guarda las fechas. Con solo la fecha, el empate lo rompía el
  orden en que el cliente concatena las listas, así que **el pase salía
  siempre después de todas las respuestas**. Es anterior al sprint (ya
  pasaba entre "creado" y las notas), pero el pase lo volvió visible. Arreglo
  sin tocar el formato de las fechas ni agregar columnas: la tabla de log
  ya es una secuencia global — toda nota escribe su fila — así que
  `db._orden_de_notas` devuelve, para cada nota, el id de su fila de log, y
  el `.sort` del cliente desempata por ahí. Vale igual para el mirror de
  empleadores. Con test de base (un pase entre dos respuestas del mismo
  minuto) y de plantilla (que el `.sort` no vuelva a mirar solo la fecha).
- **Un test propio indexaba usuarios por CUIL** en un dict, justo después de
  otro test que crea dos usuarios con el mismo CUIL a propósito. Reindexado
  por id.

### Mutation testing: el agujero estaba en mis tests

Se corrió mutación sobre las guardas de cada fase. En la Fase 3 encontró
algo real: los tests de ruteo comparaban a Ana (Rosario) contra Beto
(Córdoba), así que **el filtro de seccional solo ya los separaba** —
quitar el filtro de área seguía pasando. Se agregó
`test_dos_areas_de_la_MISMA_seccional_no_se_ven_entre_si`, que es el caso
que de verdad prueba el eje del área.

### Migraciones

Seis, todas verificadas en Postgres real con datos y con el ciclo completo
downgrade/upgrade: `c1a7d40be913` (áreas y permisos, portada, con el fix
del `UPDATE` de `ve_todas` que la versión de agosto tenía mal en el
downgrade), `d4f18a2c7b30` (áreas por seccional + admin local),
`e7b2c9d41f85` (identidad del empleado), `f8a3d05e2c17` (ruteo por área),
`a2e6f1b83d40` (pase entre áreas), `b5c8e30a91f6` (estado dentro del
mensaje). Disciplina de siempre: nullable → backfill → NOT NULL.

### `cargar_demo.py`: la estructura completa, y un bug viejo que salió a la luz

La demo pasó a cargar seccionales, áreas con **perfiles distintos** (si
todas heredan lo mismo, la pantalla de permisos parece decorativa), un
Admin de Seccional en una delegación (uno de Sede Central sería
indistinguible del Super Admin), usuarios de área, la marca de empleado de
sindicato y formularios ruteados —con y sin pase, para que se vea el
contraste en el chat. Los dos sindicatos quedaron deliberadamente
distintos: la UOM federada (3 seccionales, 7 áreas, pase entre áreas) y la
Gastronómica centralizada (1 seccional, 1 área, sin Admin de Seccional),
porque sin el contraste no se ve que el rol es opt-in.

Al correrlo contra el Postgres de desarrollo apareció un bug que estaba
desde antes y que este sprint destapó: la limpieza de sindicatos previos
**enumeraba las tablas a mano** y se quedaba corta cada vez que el esquema
crecía. Se podía correr dos veces solo si nadie había *usado* la demo; con
un trámite presentado, Postgres rechazaba el DELETE por FK y el script
moría a mitad de camino, dejando la demo cargada a medias — justo lo que el
resto del archivo se cuida de evitar. Ahora el orden **no se escribe, se
deduce**: `SQLModel.metadata.sorted_tables` viene ordenado por dependencia,
así que una pasada hacia adelante marca todo lo que cuelga del sindicato
(cuando llega el turno de una tabla, sus padres ya están marcados) y la
pasada inversa lo borra de hijo a padre. Una tabla nueva con su FK entra
sola. Verificado corriendo el script tres veces seguidas contra Postgres.


## La hora de Buenos Aires en toda la app (2026-09-11)

El servidor de Render corre en UTC. Apareció medido ese mismo día probando
los planes de Render de punta a punta: **la regla decía 22:02 y la bitácora
01:02**. Se arregló ahí nomás para esas dos tablas (`PlanProgramado` y
`CambioPlan`) con un helper local, `db._ahora_ba()`, y quedó anotado que el
resto de la app seguía igual.

El resto de la app era 54 llamadas a `datetime.now()` y `date.today()`
repartidas en `db.py` (39), `main.py` (8), `dashboard.py` (4),
`asistente.py`, `recursos.py` y `validaciones_tramite.py`. Como toda la app
compara fechas **como texto** ("AAAA-MM-DD"), esas tres horas se traducían
en bugs silenciosos de vigencia:

- una `Noticia` vigente "hasta el 30" dejaba de mostrarse a las 21:00 del
  30, no a medianoche; lo mismo `Beneficio` y cualquier `fecha_hasta`;
- una notificación enviada a las 22:30 quedaba guardada con la fecha del día
  siguiente, y lo mismo los sellos de trámites y el `procesado_en` de
  recibos que alimenta las series del dashboard.

Se notaba poco porque solo ocurre entre las 21:00 y la medianoche.

**El fix.** Un módulo nuevo, `fechas.py`, con `ahora()`, `hoy()`,
`hoy_texto()`, `ahora_texto()` y `ahora_con_segundos()`, y el reemplazo
mecánico de las 54 llamadas. `db._ahora_ba()` se borró: sus dos usos apuntan
ahora a `fechas.ahora_con_segundos()`, y el porqué de aquella primera
corrección quedó como comentario donde estaba la función.

**`ahora()` devuelve un datetime SIN zona (naive) con la hora de Buenos
Aires**, decisión explícita. Un datetime con `tzinfo` arrastraría el offset
a `isoformat()` ("...-03:00") y rompería el formato de los valores ya
escritos en la base con ese método (`Recurso.creado`), además de reventar
cualquier comparación contra un datetime naive parseado de la base. La zona
acá es un dato de entrada para saber qué hora es, no algo que viaje con el
valor.

**Los datos viejos no se migraron.** Todo lo escrito antes del fix está en
UTC y ahí queda: reescribir a mano columnas de texto con formatos distintos,
en tablas donde algunas filas (las de planes de Render) ya estaban
corregidas, es bastante más riesgoso que convivir con un salto de tres horas
en los registros anteriores a esta fecha. En la práctica solo se nota
mirando sellos viejos de hora.

**El test que importa** no es ninguno de los que comprueban el helper, sino
`test_fechas.test_ningun_modulo_de_la_app_le_pide_la_hora_al_servidor`:
recorre los `.py` de la raíz —excluyendo la suite, los scripts que corren en
la PC del desarrollador y el propio `fechas.py`— y falla nombrando archivo y
línea del que vuelva a usar la hora del servidor. Es **fail-closed**, igual
que `PERMISOS_RUTAS`: un módulo nuevo entra a la lista solo, sin que nadie
se acuerde de agregarlo. Mira el árbol de sintaxis y no el texto, así un
comentario que nombre `datetime.now()` no lo hace fallar, y no toca
`datetime.now(ZONA)` ni `datetime.now(timezone.utc)`, que son usos
legítimos y explícitos (`planificador.py`, `render_admin.py`).


## Afuera SQLite: la suite pasa a Postgres (2026-09-11)

Hasta este día el proyecto tenía dos motores: Postgres en Render y en el
desarrollo local con Docker, y SQLite como fallback -- sin `DATABASE_URL`,
`db.py` caía a un archivo en `DB_PATH`. La suite entera vivía ahí:
`conftest.py` forzaba `DATABASE_URL=""` y cada uno de los 64 `test_*.py`
armaba su propio SQLite temporal. Era rápido y no necesitaba nada levantado.

**El problema es que validaba un motor que el proyecto no usa**, y eso no es
una objeción teórica: el mismo día en que se revisó, la suite estaba dando
por buenos tres defectos y afirmando un comportamiento inexistente.

**Lo que SQLite tapaba.** Los tres primeros aparecieron en los tests de
Encuestas Fase 0, recién escritos, al correrlos contra Postgres:

1. **Claves foráneas sin validar.** Los tests creaban encuestas con
   `sindicato_id=1`, un sindicato que no existía. SQLite no valida FK por
   defecto y el INSERT pasaba; Postgres lo rechaza con
   `ForeignKeyViolation`, que es lo que hubiera pasado en producción.
2. **Suponer la base recién nacida.** El test del umbral daba por hecho que
   no había fila de `ConfiguracionPlataforma`. Cierto en un archivo nuevo de
   SQLite, falso en cualquier base que viva más de una corrida.
3. **Consultas sin acotar.** Un participante se buscaba por CUIL en TODAS
   las encuestas: `MultipleResultsFound` en la segunda corrida.

El cuarto es el más interesante, porque no era un test flojo sino un test
que afirmaba **lo contrario de lo que hace la app**. `dashboard.limites_bruto`
calcula los extremos del slider de remuneración con `percentile_cont(0.01)` y
`(0.99)`, y tenía una rama para SQLite que caía a `MIN/MAX` con el comentario
"para bases chicas es lo mismo". No es lo mismo: con brutos de 500.000,
700.000 y 900.000, los percentiles dan **504.000 y 896.000**. El test
afirmaba 500.000 y 900.000 -- verde durante meses, describiendo un
comportamiento que la app no tiene en ningún entorno real.

**Lo que se hizo.**

- `conftest.py` crea una base **Postgres** descartable por proceso de pytest
  (`mitrabajo_test_<pid>_<azar>`), le instala la extensión `vector` y le
  arma el esquema con `create_all`; al terminar la borra. El nombre lleva el
  PID porque la convención es un archivo por proceso: dos corriendo a la vez
  nunca comparten base, igual que antes no compartían archivo.
- El esquema de la base de test sale de `create_all` y no de Alembic: correr
  59 migraciones por archivo multiplicaría por diez lo que tarda la suite.
- `db.py` **exige** `DATABASE_URL` y levanta un error explicando qué hacer.
  Desaparecieron `USANDO_POSTGRES`, `DB_PATH` y todas las ramas por motor
  (el `sqlite_sequence` de `testcarga`, el `return` temprano de
  `_sincronizar_secuencias`, el `create_all` de `init_db`, la rama MIN/MAX
  del dashboard, las guardas de `cargar_demo.py`, `medir_dashboard.py` y
  `carga/preparar_datos.py`).
- Los 64 `test_*.py` perdieron el preámbulo de tempfile/DB_PATH (y 98
  imports que quedaron sin uso).
- `crear_tablas()` sobrevive con un solo propósito, documentado: armar el
  esquema de la base de test.

**La trampa que quedó, y su red.** Varios `test_*.py` terminan con
`if __name__ == "__main__": pytest.main([__file__])`. Corridos así, el módulo
se importa como `__main__` **antes** de que pytest cargue `conftest.py`: el
engine queda apuntando a la base del `.env` -- la de desarrollo, con datos de
verdad -- y el test la llenaría de basura. `conftest.py` detecta que `db` ya
estaba importado y corta con un mensaje. La regla, igual, es más simple:
los tests se corren con `python -m pytest`.

Si pytest muere de mala manera quedan bases `mitrabajo_test_*` sueltas:
`python chequeo.py --limpiar-bases-de-test` las borra.

**Costo real de la mudanza**: 3 archivos de test con arreglos de fondo
(`test_cargar_demo_areas`, `test_cargar_demo_empleadores` -- los dos
forzaban `DATABASE_URL=""` en el subproceso -- y `test_dashboard`, con la
afirmación corregida), más uno de regalo: el bloque `__main__` de
`test_tests_carga.py` llamaba a una función renombrada hacía tiempo y nadie
se había enterado, porque bajo pytest ese bloque no corre. La suite quedó en
**725 tests, 77 archivos, todo en verde contra Postgres 16**.

## Módulo Encuestas (2026-09-11/12) — el anonimato en la forma de las tablas

Plan acordado decisión por decisión **antes de tocar código**, en
[`SPRINT_ENCUESTAS.md`](SPRINT_ENCUESTAS.md): 24 decisiones, modelo de
datos, seis fases y cuatro tests de privacidad. Este archivo cuenta cómo
salió.

### La premisa: si no se puede demostrar con un test, no se promete

El módulo le pregunta cosas al padrón y muestra los resultados agregados.
La mitad del valor está en que el afiliado conteste con franqueza, y eso
depende de una promesa: *"queda registrado que participaste, nunca qué
respondiste"*. Una promesa así no se sostiene con un cartel en la pantalla.

**Lo que la sostiene es la forma de las tablas**, y son cuatro cosas que
solo sirven juntas:

1. Las filas del **padrón** (`EncuestaParticipante`) se crean AL PUBLICAR,
   una por destinatario, y responder solo prende un booleano. Su orden de
   `id` es el del padrón, no el de las respuestas.
2. La **urna** (`RespuestaEncuesta`) guarda el DÍA, nunca la hora. Sin
   timestamp fino no hay forma de ordenar las respuestas en el tiempo para
   alinearlas con nada.
3. El padrón NO guarda cuándo respondió cada uno. La curva de ritmo del
   dashboard sale del día que guarda la urna.
4. La urna no tiene ninguna columna que apunte a una persona: ni CUIL, ni
   id de participante, ni sesión.

Sacá una sola de las cuatro y el orden de inserción alcanza para
reconstruir quién contestó qué. Hay un test por cada una, y **miran la
forma de las tablas, no el comportamiento de una ruta**: si alguien le suma
a la urna una columna que lleve a una persona, fallan aunque la app siga
andando — que es exactamente para lo que están.

En una encuesta **nominal** el vínculo sí existe, pero vive en su propia
tabla (`RespuestaNominal`) y **con la flecha apuntando a la urna**, no al
revés. Así `RespuestaEncuesta` sigue sin ninguna columna que lleve a
alguien, y el anonimato de las anónimas no depende de que alguien se
acuerde de dejar un campo en NULL.

### Tablas propias, no las de Trámites

`TipoTramite` arrastra código de expediente, área destino obligatoria,
pases, estados, chat y validaciones, nada de lo cual aplica. Y
`RespuestaTramite` cuelga de un `Tramite` que cuelga de un CUIL, lo que
rompería el anonimato **en la raíz del modelo**. Se reusó el vocabulario de
`CampoTramite.tipo_dato` y el constructor con vista previa; las tablas, no.
Mismo criterio explícito que ya rige entre trabajador y empleador: duplicar
antes que compartir.

### Todo lo que es una promesa lo arma el servidor

El disclaimer que ve el afiliado, los borradores de los avisos y el texto
del recordatorio **no están en el JS**. Salen de `encuestas.py`
(`disclaimer()`, `texto_aviso()`, `texto_noticia()`) y la pantalla los
pide. El motivo es siempre el mismo: el disclaimer es una promesa sobre qué
se guarda y no puede haber dos versiones; el lanzamiento y el recordatorio
tienen que decir lo mismo sobre el anonimato, y dos textos escritos en dos
lugares se desincronizan solos.

### El umbral vive en el SQL

Un grupo de una encuesta anónima con menos de N respuestas (5 por defecto,
configurable por plataforma) **no se calcula, no se cuenta y no viaja**: el
endpoint devuelve `oculto: true` y `preguntas: []`. Esconderlo en la
pantalla no sería ninguna protección — el JSON se lee con el inspector, y
ese es el tercero de los cuatro tests de privacidad.

El umbral se congela **al publicar**: si plataforma lo cambia después, una
encuesta ya cerrada no empieza a mostrar u ocultar cosas distintas.

**Y solo rige en las anónimas.** En una nominal el admin ve respuesta por
respuesta con nombre y apellido: es lo que el afiliado aceptó al responder
una encuesta que dice "nominal" en la cara, y lo que el CSV nominal
entrega. Aplicarlo ahí escondería en pantalla datos que el mismo módulo
exporta dos clics más allá.

### Cosas que se aprendieron construyéndolo

**La participación no se cuenta con `COUNT(*)` de la urna.** Una pregunta
múltiple deja varias filas por persona y un ranking deja una por opción: la
lista del panel informaba "391 de 106", que parece un error del sistema.
Hoy la lista cuenta gente (del padrón) y el dashboard cuenta personas con
una **pregunta testigo** — una obligatoria de las que dejan exactamente una
fila por persona, porque una respuesta sin obligatoria se rechaza entera y
entonces su cantidad de filas ES la cantidad de personas. Apareció con la
demo, que fue la primera vez que hubo volumen suficiente para que se notara.

**Chart.js se va al infinito** con `maintainAspectRatio: false` si el
contenedor crece con el canvas: paneles de 14.000px de alto. La altura la
fija siempre un envoltorio posicionado, nunca el atributo `height` del
`<canvas>`.

**El ranking no se grafica crudo.** "1" es la prioridad más alta, así que
una barra corta leyéndose como "lo más importante" es al revés de lo que el
ojo espera. Se grafica la prioridad —`(n+1)` menos la posición promedio—,
que arranca en cero y se lee sola; la posición real va en el tooltip.

**Una fecha ISO en un texto que lee una persona se lee como un mensaje del
sistema.** "Se puede responder hasta el 2026-10-12". De ahí salió
`fechas.dia_legible()` y el filtro `|dia` de las plantillas.

**El paso de avisar no es un lujo.** Publicar una encuesta y que nadie se
entere de que existe es la falla más común y la más cara, así que publicar
deja al admin en el paso de comunicación con los textos ya escritos. Y la
notificación va SIEMPRE al padrón fijado de la encuesta, nunca a un
criterio elegido aparte: si no, "leídas / no leídas" se mediría contra un
universo distinto al de "respondieron" y los dos números del dashboard no
se podrían comparar.

**El recordatorio lleva freno: uno por día.** Cuatro recordatorios y el
afiliado apaga las notificaciones de la app — y ahí se pierde el canal para
todo, no solo para encuestas. Va solo a los que faltan, que se sabe del
padrón sin mirar la urna, así que funciona igual en las anónimas.

**La seccional ve la encuesta central, y eso obligó a un freno nuevo.**
Hasta la Fase 4 una seccional no veía las encuestas de sede central, así
que esconder los botones alcanzaba. Desde N18 las ve (con los resultados
recortados a su gente, impuesto desde la sesión y no desde un parámetro),
y entonces hizo falta `_exigir_alcance_encuesta`: sin él, un admin de
seccional arma el POST a mano y edita, publica, cierra o borra la nacional.

### La demo tuvo que crecer

El módulo no se puede mostrar con tres afiliados: el umbral escondería
absolutamente todo y la evolución no existiría. `demo_encuestas.py` siembra
96 afiliados sintéticos repartidos entre las tres seccionales de la UOM y
**tres tomas de la misma encuesta** en el tiempo, con una historia adentro
que se puede contar en voz alta mirando la pantalla: el clima mejora, la
preocupación se corre del sueldo a la seguridad, y **Córdoba mejora menos
que Rosario** — para que el filtro por seccional muestre algo y no tres
curvas iguales. Más una nominal abierta, que es la que muestra el CSV con
nombre y apellido.

Todo pasa por las funciones de `db` y no por INSERT directo, mismo criterio
que el resto de `cargar_demo.py`: la demo no puede quedar en un estado que
la aplicación real no sepa producir. Lo único que se toca a mano después es
la ventana de cada toma, el día de sus respuestas y la fecha de su
historial — porque una encuesta que cerró hace cuatro meses no se puede
responder hoy, y sin historia no hay evolución que mostrar.

### Lo que quedó afuera, a propósito

Encuestas a **empleadores** (duplicarían el módulo entero y además la
respuesta de una empresa no es anónima en los hechos), **NPS** y preguntas
**matriz**, **reabrir** una encuesta cerrada (se duplica y se lanza otra
ronda, que queda como un hecho separado y auditable) y **agregar
preguntas** a una encuesta que ya tiene respuestas.

## Georreferenciación de Seccionales y domicilios (2026-09-12)

Pedido de Sd, acordado decisión por decisión ANTES de tocar código (las
preguntas fueron de a una y las respuestas cambiaron tres veces el alcance
del sprint). Le da ubicación geográfica a las Seccionales y la usa en cinco
lugares: alta guiada, ficha de consulta, "Mi seccional" del afiliado, mapa
del Panel Sindical y "Seccionales cerca de mí".

### El alcance creció en la conversación, no en el código

El prompt original hablaba solo de seccionales. Al preguntar por la
duplicación entre `Seccional.direccion` (texto libre) y el `direccion_texto`
que el plan pedía, Sd contestó dos cosas: que el texto viejo era provisorio y
no importaba perderlo, y que **el domicilio del trabajador se iba a cargar
igual que el de la seccional, con las mismas especificaciones**. Sobre eso
salió la pregunta de si el domicilio del afiliado también se geocodifica: la
respuesta fue sí, con coordenadas exactas y confirmación en el mapa.

Eso convirtió una feature de seccionales en una de **domicilios**, y de ahí
sale la decisión que ordena todo el sprint: `Seccional` y `Trabajador`
comparten el MISMO bloque de once campos, con los mismos nombres y los mismos
tipos (`geo.CAMPOS_DOMICILIO`), y `test_seccional_geo.py` lo verifica contra
las dos tablas. Antes eran parecidos pero no iguales — en el trabajador
`piso` y `ciudad`, en la seccional nada —, y dos nombres para lo mismo es
exactamente lo que hace que cada pantalla arme la dirección a su manera. Se
renombraron a `piso_depto` y `localidad`: un rename conserva los datos.

No se usó un mixin de SQLModel para compartir los campos aunque sería más
DRY. El contrato se verifica con un test, que es la forma que el proyecto ya
usa para las promesas que no se pueden dejar libradas a la memoria
(`test_fechas.py` recorre módulos con `ast` por la misma razón), y así los
modelos siguen leyéndose explícitos como el resto de `db.py`.

### Tres defectos que aparecieron probando contra las APIs de verdad

Los tests con respuestas simuladas pasaban. Los tres salieron al llamar a
Georef y Nominatim de verdad, y los tres habrían llegado a la demo:

1. **`Bv. San Juan 430` en Córdoba devuelve CERO resultados** y `Boulevard
   San Juan 430` la encuentra. Nominatim no expande abreviaturas, y las
   direcciones argentinas están llenas de "Av.", "Bv.", "Gral.", "Pte.". Se
   expanden para CONSULTAR y se guarda lo que la persona escribió: si el
   cartel de la esquina dice "Bv. San Juan", la dirección de la seccional
   dice lo mismo.

2. **El parámetro `city` de Nominatim orienta pero NO acota.** "San Juan 430,
   Córdoba" devuelve esa calle en Morrison y en Alicia, a 200 km de Córdoba
   capital, y las devuelve PRIMERO. Sin corte, el admin elegía de una lista
   donde el primer globo estaba en otra ciudad y no tenía forma de darse
   cuenta. Ahora se descarta todo lo que caiga a más de 60 km del centroide
   de la localidad pedida y se ordena por cercanía a ese centro.

3. **En CABA no hay "localidades".** Georef modela los 49 BARRIOS
   (Constitución, Retiro, Recoleta…) como localidades de la Ciudad, así que
   nadie que escriba una dirección porteña va a tipear una localidad que
   resuelva — y sin embargo Nominatim encuentra "Av. Independencia 1200"
   perfectamente. La primera versión cortaba con un error y dejaba **toda la
   Capital imposible de georreferenciar**. Ahora una localidad que Georef no
   reconoce no es un error: se busca la calle igual y, si hace falta un
   centroide de respaldo, se cae al de la provincia.

Un cuarto lo encontró un test: una respuesta de Nominatim con `lat` ilegible
reventaba el alta entera. Se descarta ese candidato y se sigue — misma regla
que `validador.a_numero` con lo que devuelve la IA: la salida de un tercero
no es un contrato.

### SQLModel acepta una columna que ya no existe y la tira en silencio

El más caro, y no lo mostró ningún test: `Seccional(direccion="Av. Falsa
123")` sobre un modelo que ya no tiene esa columna **no falla**. Pydantic la
descarta y el objeto se guarda sin dirección. Los cinco cargadores
(`cargar_demo`, los dos lotes, `medir_dashboard`, `carga/preparar_datos`)
seguían pasando el kwarg viejo y perdían el dato sin un solo error. Apareció
al correr `cargar_demo.py` contra una base limpia y mirar la tabla, que es
justamente lo que la suite no hace.

La lección práctica: después de un rename de columna, **correr los
cargadores de verdad**, no solo la suite.

### Qué decide el servidor y qué el navegador

- **La dirección que se muestra la arma el SERVIDOR** (`armar_direccion_texto`),
  por el mismo motivo que el disclaimer de Encuestas: si la tabla del panel,
  la ficha y la app del afiliado la compusieran cada una a su manera, habría
  tres direcciones distintas para la misma seccional y ninguna sería "la"
  dirección. Ahí apareció un detalle que solo se ve con datos: en CABA la
  localidad y la provincia son el mismo nombre, y toda dirección porteña lo
  escribía dos veces.
- **La ubicación del teléfono NO viaja al servidor.** El permiso se pide al
  tocar el enlace (nunca al abrir la app) y con el texto que explica para qué;
  la posición se usa para ordenar la lista y se descarta. Por eso la distancia
  se calcula en el navegador. Hay un test que recorre las rutas de la app
  buscando alguna que pudiera recibirla, y que verifica que `/api/seccionales`
  devuelva lo mismo con o sin `lat`/`lon`: es la promesa que la pantalla le
  hace al afiliado antes de pedirle el permiso, y tenía que ser demostrable.
- **La tasa y la caché son del servidor.** Nominatim permite un pedido por
  segundo y bloquea por IP al que se pasa. El candado es POR PROCESO y Render
  corre un worker por núcleo, así que el peor caso son N pedidos por segundo:
  se acepta a ojos abiertos porque geocodificar lo dispara una persona
  apretando "Buscar", de a una dirección, y `GeoCache` se come los repetidos.
  Si algún día no alcanza, el patrón que el proyecto ya usa para coordinar
  instancias es un UPDATE condicional (`db.reclamar_plan_programado`).
- **`GeoCache` no tiene `sindicato_id`**, única excepción consciente al
  aislamiento total. Guarda la respuesta de una API pública a una dirección
  normalizada ("santa fe|rosario|san martin|850"), que no es dato de nadie;
  ponérselo mataría el reuso —dos gremios con seccional en la misma cuadra
  pedirían dos veces, gastando el mismo presupuesto de 1/s— sin proteger nada,
  porque ninguna pantalla lee esa tabla.
- **El domicilio del afiliado lo edita el afiliado**, así que el endpoint de
  geocodificación no es solo de admins: queda expuesto a todo el padrón. De
  ahí el tope de 20 por hora **por CUIL**, y no por IP — en un gremio con wifi
  compartido la IP es la misma para todo el edificio y un tope por IP
  castigaría a los cien que no hicieron nada.

### El mapa del Panel es un selector, y por eso ignora su propio filtro

Tocar un marcador aplica el filtro por esa seccional al resto del tablero,
con el mismo mecanismo que los gráficos (el chip de filtro activo se prende
igual). Si el endpoint respetara el filtro de seccional, tocar un marcador
dejaría el mapa con un solo punto y no habría forma de volver: es el mismo
criterio con el que `diferencias_empresa` ignora el filtro de resultado
porque ese gráfico ES de los que tienen diferencias.

Los agregados reusan los tres constructores de WHERE que ya existían
(`_sql_recibos` / `_sql_tramites` / `_sql_notificaciones` con `forzar_join`)
agrupando por `seccional_id`, así el aislamiento por `sindicato_id` viaja
adentro de esos WHERE y no se puede olvidar en la consulta nueva. Dos de los
seis indicadores (afiliados y "ingresó al menos una vez") son una foto del
padrón y no se mueven con el período, igual que el KPI "Afiliados
registrados"; la pantalla lo dice para que no parezca un error. Medido con la
demo cargada: 29 ms, contra el criterio de 1 s del panel.

La escala de color es FIJA de la app y no la marca del sindicato: es
cuantitativa, y con el acento de cada gremio la misma intensidad significaría
otra cosa en cada tenant. El `--destacado` queda reservado, como en todo el
panel, para la seccional seleccionada. El radio del círculo va por **raíz
cuadrada** de los afiliados: el ojo compara áreas, y con radio lineal el doble
de afiliados se ve cuatro veces más grande.

Las seccionales sin coordenadas no van al mapa pero tampoco desaparecen: se
listan en un aviso. El enlace para ir a ubicarlas aparece SOLO si esa persona
tiene la sección "seccionales" — ver el mapa y cargar una dirección son
permisos distintos, y ofrecer un botón que va a dar 403 es peor que no
ofrecerlo.

### El alta masiva y el proceso en segundo plano

Cien direcciones a un pedido por segundo son cien segundos con el navegador
colgado, y Nominatim bloqueando de paso. Así que la masiva suma seccional
(por NOMBRE, sin distinguir mayúsculas ni tildes: a una planilla se pega
"Rosario", no el id 7) y CP, y guarda todo `sin_geo`. El botón
"Georreferenciar pendientes" los ubica después, de a uno, en un hilo —mismo
criterio que la indexación del convenio en `rag.py`—, y cada fila se guarda
apenas se resuelve: si el proceso se corta a la mitad (un redeploy de Render,
que pasa seguido), lo hecho queda hecho y la próxima corrida sigue desde ahí.

El avance vive en la tabla `GeoPadron` y no en memoria del proceso, porque
Render corre un worker por núcleo: el hilo que trabaja está en uno y la
pantalla que pregunta el avance puede caer en otro. Con un diccionario en
memoria, la barra de progreso mostraría cero para siempre. Y una corrida que
no da señales por 15 minutos se da por muerta, para que un proceso caído no
deje el flag en "corriendo" bloqueando a todos.

### Lo que encontró el robot E2E

Dos cosas que ninguna prueba de servidor podía ver:

- **"Cancelar edición" quedaba inalcanzable.** El botón vivía dentro del paso
  1 del asistente, y editar una seccional abre en el paso 2 (con el globo ya
  puesto, que es lo que uno viene a corregir). Pasó a vivir junto a la tira de
  pasos, visible en los tres.
- **El rediseño "Hilo" pintaba los candidatos de ámbar.** La regla
  `button:not(.sec):not(.mini)…` de `admin.html` alcanza a todo botón que no
  esté en su lista de excepciones, así que las tarjetas de candidato —que son
  `<button>`— salían con el fondo de acento y la tipografía condensada en
  mayúsculas, en vez de la tarjeta clara que corresponde. Se sumó `.geo-cand`
  a la lista, que es como el proyecto ya resuelve esto.

Un tercer hallazgo es del entorno y no de la app, pero vale anotarlo: en la
portada del trabajador el evento `load` no llega nunca si las teselas de OSM
no resuelven (quedan colgadas), así que los robots esperan la navegación con
`wait_until="commit"` y no la carga completa. Lo correcto igual: lo que
interesa es haber entrado, no que haya terminado de dibujarse un mapa de un
tercero.

### La demo

Los tres sindicatos quedan con cuatro o más seccionales georreferenciadas en
provincias distintas y con trabajadores y recibos repartidos. La Gastronómica
pasó de UNA seccional a cuatro y ahora se le corre el lote, que antes no se
le corría; **sigue siendo el sindicato centralizado de la demo** —sin Admin
de Seccional ni áreas por delegación—, porque ese contraste con la UOM es lo
que muestra que el rol es opt-in. Tener delegaciones y tener un rol de
delegación son dos cosas distintas.

Las direcciones son ficticias pero verosímiles: no se conocen con certeza los
domicilios reales de esos gremios y no se inventan como si lo fueran. Las
coordenadas SÍ son reales para esa esquina —se geocodificaron una vez, a
mano— y se guardan como `manual` justamente para no dar a entender que son
domicilios verificados del sindicato. Las seccionales genéricas del lote (las
que recibe La Bancaria, que no tiene propias) llevan el centroide real de su
ciudad y van como `aproximada`, que es exactamente lo que son: el centro de
la localidad, no la puerta.

## El esquema de la suite no era el de producción (2026-09-12)

Salió de una comparación que se hizo al pasar, verificando la migración de
georreferenciación: `create_all` (los modelos, que es como la suite arma su
base) producía `json` donde Alembic produce `jsonb`. **Quince columnas**, en
trece tablas: `modulos_habilitados`, `semaforo_datos`, los dos
`destino_seccionales`, los tres `criterio_valores`, los dos
`reglas_consistencia`, los dos `validaciones`, los dos `advertencias`,
`filtros` y `cortes`.

Las migraciones venían usando `sa.JSON().with_variant(postgresql.JSONB(),
"postgresql")` desde el principio; los modelos, `Column(JSON)` pelado. Nunca
falló nada, y ese es justamente el problema: para leer y escribir un dict
entero los dos tipos se comportan igual. La diferencia aparece en lo que
`json` NO tiene — operador de igualdad, contención (`@>`), índices GIN —, así
que la primera consulta que usara cualquiera de esas cosas habría andado en
la suite y roto en producción.

Es el mismo defecto que motivó sacar SQLite el 2026-09-11 ("la suite entera
validaba contra un motor que el proyecto no usa"), pero adentro del mismo
motor, y por eso invisible hasta que alguien compara los dos esquemas columna
por columna.

### Lo que se arregló y lo que no

Los modelos pasaron a declarar `db.JSON_TIPO`, la misma expresión de las
migraciones. **No hizo falta ninguna migración**: producción ya tenía `jsonb`;
el que mentía era el modelo, y con él la base de la suite.

Quedaron siete columnas en `json` —`alias` de Concepto, los tres `detalle`,
`fragmentos_usados`, `parametros`, `resumen`— porque sus migraciones son
anteriores a la variante y la base LAS TIENE así. El modelo dice lo que la
base tiene, que es el invariante que importa. Pasarlas a `jsonb` sería mejor
(indexables, comparables) pero exige un `ALTER COLUMN ... TYPE jsonb` que
reescribe tablas con datos: es otro cambio, con su propia decisión.

De paso quedó corregido CLAUDE.md, que afirmaba que `alias` y `detalle` ya
eran jsonb. No lo eran.

### El test que faltaba desde julio

`conftest.py` prometía `test_migraciones.py` desde que la suite pasó a
Postgres ("que el esquema de las migraciones coincida con el de los modelos
es otra cosa, y se verifica aparte") y ese archivo **no existía**. Ahora sí:
levanta una base con `alembic upgrade head` y la compara contra la de
`create_all` en tablas, columnas, tipos y obligatoriedad. Tarda 1,7 segundos
porque las migraciones enteras corren en 1,4.

Alembic va en un SUBPROCESO y no con `command.upgrade` en el mismo proceso:
`migrations/env.py` usa `db.engine` directamente —a propósito, para leer
DATABASE_URL igual que la app— e ignora la URL de `alembic.ini`, así que
llamarlo desde el test levantaba las migraciones sobre la base de la suite,
que `create_all` ya había llenado, y reventaba con "relation already exists".
Con el subproceso se corre igual que lo corre una persona.

Y encontró algo más en la primera corrida: **ocho columnas JSON que el modelo
dejaba nulas y la base declara NOT NULL**. `sa_column=Column(...)` pisa al
`Field`, y un `Column` sin `nullable` nace nullable: un test podía guardar
`None` en `modulos_habilitados` y pasar, donde producción lo rechaza. También
se alinearon hacia lo que corre.


### Y las últimas siete (mismo día)

Con los modelos ya alineados, quedaban siete columnas que eran `json` en los
dos lados --consistentes, pero no lo que CLAUDE.md decía--: `alias` de
Concepto, los tres `detalle` (Reporte, ReciboVerificado, EnvioSindicato),
`fragmentos_usados`, `parametros` y `resumen`. Se convirtieron todas
(`d2c8f04a6b31`), así que **el proyecto ya no tiene ninguna columna `json`**.

El riesgo se midió ANTES de escribir la migración, no después:

- **Orden de las claves.** `jsonb` normaliza el orden de los objetos pero
  CONSERVA el de los arrays. Se revisó qué recorre el código en orden:
  `discrepancias`, `alertas`, `log`, `respuestas`, `alias` -- todos arrays.
  Nada itera claves de objeto para mostrar.
- **Tiempo de la reescritura.** Sobre una copia de la demo con 15.000 recibos
  (25 MB en `reciboverificado`), las siete conversiones tardaron 1,5
  segundos; a las 50.000 del banco de pruebas del panel serían unos 5. En
  Render esto corre en el Pre-Deploy con la versión anterior sirviendo, así
  que son segundos de espera en un momento que ya iba a tener un reinicio. A
  millones de filas habría que hacerlo de otra forma (columna nueva, backfill
  por lotes, swap); a esta escala no se justifica.
- **Datos que no castean.** `jsonb` rechaza la secuencia de escape de NUL
  dentro de una cadena y `json` la acepta: es el único modo de falla real. No
  hay ninguna en las 21.000 filas de las tres tablas de la demo. Si apareciera
  en producción, el cast aborta, la migración revierte entera y el deploy se
  corta con la versión vieja intacta -- falla del lado seguro. El docstring de
  la migración deja el síntoma y la consulta para encontrarla.

Verificado además sobre la base de demo REAL y no una sintética: 2,4 segundos
de punta a punta, y los 15.000 recibos con su `detalle` entero después.

### Dos ajustes de uso, probando con datos reales (2026-09-12, noche)

Pedidos de Sd después de usarlo en Pruebas:

- **El modal de perfil, 20% más ancho en desktop** (480 -> 576px). La regla va
  scopeada a `#overlay-perfil` y dentro de `@media (min-width: 700px)`:
  `.modal-notif-caja` la comparten CUATRO overlays --perfil, notificaciones,
  mapa en pantalla completa y "cerca de mí"-- así que ensanchar la clase los
  movía a todos. En teléfono no cambia nada, ahí ya ocupa el ancho completo.
- **Al consultar o editar un trabajador ya ubicado, el mapa se abre solo.**
  Quien abre la ficha de un afiliado viene a ver dónde vive o a corregirlo:
  obligarlo a apretar "Ubicar en el mapa" para ver algo que ya existe es un
  clic de más sobre información que ya está. Sin coordenadas no se dibuja
  nada, que es lo correcto. Como en ese caso no hay entre qué elegir, la
  columna de candidatos se esconde y el mapa toma el ancho completo (`.geo-con-
  lista.sin-lista`); volver a apretar "Ubicar" la trae de nuevo.

Y algo que apareció mirando la pantalla: el texto de ayuda decía "**Encontramos**
la dirección exacta" sobre un domicilio guardado la semana pasada, donde no se
acababa de buscar nada. Son dos momentos distintos y no pueden compartir el
texto, así que `geo.py` suma `AYUDA_GUARDADA` al lado de `AYUDA_PRECISION`
--los textos los sigue armando el servidor, por lo mismo de siempre-- y lo usan
tanto el domicilio del afiliado como la edición de una seccional ya ubicada,
que tenía el mismo desajuste.

## Qué se le exige a cada domicilio, y modales que se mueven (2026-09-13)

Tres cosas en un mismo bloque, las tres pedidas por Sd después de probar la
georreferenciación en La Bancaria. La primera venía de una pregunta suya:
¿conviene exigir la georreferenciación exacta, que hace más difícil el alta a
quien no está acostumbrado, o se tolera provincia y ciudad sin lo fino? Su
respuesta fue que **depende del actor**, y eso es lo que se implementó.

### La seccional va en la puerta

"La dirección de las seccionales sí debiera ser exacta, además es un número
finito y lo carga el sindicato."

Hasta acá una seccional se podía guardar `sin_geo`, y estaba escrito como una
virtud: "que una API de terceros no responda no puede impedir dar de alta una
delegación". Lo que ese razonamiento no miraba es qué hace el afiliado con esa
fila: toca "Cómo llegar" y el teléfono lo lleva **al punto guardado**. Con
`aproximada` —el centroide de la localidad, que es lo que devuelve el
geocodificador cuando no encuentra la altura— eso significa el centro de la
ciudad, sin ningún aviso. Y con `sin_geo` la seccional no aparece ni en el mapa
del Panel ni en la app: se cargaba y no servía para nada.

Así que ahora `POST /admin/seccional` exige provincia, localidad, calle y
altura (`geo.OBLIGATORIOS_SECCIONAL`) **y** un `precision_geo` en
`geo.PRECISIONES_SECCIONAL`, que son exactamente dos: `exacta` y `manual`.

Lo interesante es por qué `manual` sí y `aproximada` no, cuando el error en
metros puede ser parecido: **lo que cambia es quién responde por el punto.**
`aproximada` la puso una API que no encontró la dirección; `manual` la puso una
persona que miró el mapa y arrastró el globo hasta la puerta. Eso convierte a
`manual`, además, en la vía de escape que salva la vieja promesa: si Georef y
Nominatim están caídos, el asistente ahora ofrece "Ubicar a mano en el mapa",
que abre Leaflet en el centro del país (`geo.CENTRO_ARGENTINA`, una constante,
sin llamar a nada) y deja marcar el punto tocando —para eso `mapa.js` sumó
`alTocar`—. Las teselas son un tercer servicio, independiente de los dos
geocodificadores. **Ninguna API de terceros bloquea el alta; lo único que
cambió es que el resultado tiene que ser un punto y no un casillero vacío.**

En la pantalla: se fue el botón "Seguir sin ubicar", "Continuar" nace
deshabilitado y se habilita cuando el punto sirve (`secUbicada()`, espejo de
`geo.ubicacion_precisa`), y "Buscar" avisa qué falta antes de ir a ninguna
parte. La validación está en los dos lados a propósito: el botón deshabilitado
se saltea con un POST armado a mano, y un formulario que deja mandar algo que
el servidor rechaza es una pantalla que miente.

Efecto colateral que valía la pena: las seccionales `aproximada` que ya existen
(las genéricas del lote sintético) ahora avisan en la app del afiliado que el
punto es el centro de la localidad. No se pueden crear más así, pero las que
hay tienen que decir lo que son.

### Del afiliado, provincia y localidad

"Es muy difícil para el sindicato tener info sin esos datos al menos."

`geo.OBLIGATORIOS_AFILIADO` son dos campos y nada más. Con provincia y
localidad el sindicato ya puede agrupar, dirigir noticias por seccional y ver
dónde vive su gente; pedirle la altura y que confirme un globo a alguien que
se está registrando desde el teléfono es la forma más barata de perderlo en la
puerta. Todo lo demás se muestra igual, con "(opcional)" al lado —una
obligatoriedad que no se ve es una trampa, y un campo opcional que parece
obligatorio es abandono—.

Rige en las **cuatro** puertas por las que entra un domicilio, porque una sola
que no valide vuelve inútiles a las otras tres: alta manual del admin, alta
masiva, registro del afiliado y su perfil. Y la pregunta la contesta una sola
función, `geo.faltan_campos`: si cada ruta decidiera por su cuenta, el mismo
domicilio pasaría o no según por dónde se cargó, que es el defecto que el
bloque compartido de campos vino a corregir.

Dos decisiones finas:

- **El alta masiva valida por LÍNEA, no por lote.** Una planilla de 500 filas
  no se rechaza entera porque tres no traigan la provincia: las que faltan
  quedan afuera y la pantalla dice cuántas y muestra tres de ejemplo (casi
  siempre es la misma columna en todas). Esa ruta ya venía descartando en
  silencio las líneas sin CUIL o sin nombre —contaba las altas en una variable
  que después no usaba—, así que el sindicato podía creer que cargó 500 y tener
  497. Ahora el conteo se ve. De paso apareció que `err=datos` del alta
  individual no se mostraba en ninguna parte: el alta fallaba y la pantalla
  volvía igual, sin decir nada.
- **En el registro el domicilio se guarda como un BLOQUE.** La primera versión
  fusionaba campo por campo, conservando lo que el padrón ya tenía, y el
  resultado era peor que cualquiera de las dos fuentes: alguien que declaraba
  vivir en La Plata terminaba con la calle que el padrón tenía de Rafaela, o
  sea una dirección que no existe en ningún lado. **Un domicilio es UN dato, no
  seis.** Así que o reemplaza entero al anterior o no toca la fila, y manda la
  persona: es su dirección, la está declarando ahora, y el perfil ya la deja
  cambiarla un minuto después —pedirle dos campos obligatorios para después
  descartarlos sería un formulario que miente—. Si lo que escribe es idéntico a
  lo que había, la fila no se toca: reescribirla le borraría las coordenadas
  (el alta escribe `sin_geo`, no geocodifica) y la mandaría de nuevo a la cola
  de georreferenciación estando ya ubicada.

Y **en el registro no se llama a ninguna API**, por lo mismo que en el alta
masiva: una espera de ocho segundos contra un servicio ajeno en el camino del
alta es el peor lugar posible. Las filas quedan `sin_geo` **con localidad**,
que es exactamente lo que "Georreferenciar pendientes" procesa después — o
sea que exigir estos dos campos es lo que hace que ese proceso sirva para
algo.

Los tres cargadores de demo pasaron a darle a cada afiliado la localidad y la
provincia **de su seccional** (antes: `cargar_demo.py` no ponía ninguna,
`cargar_lote_sindicato.py` sorteaba la provincia al azar —gente de la seccional
de Rosario viviendo en Córdoba— y `demo_encuestas.py` la tenía escrita a mano).
Un padrón de demo sin esos campos mostraría justo lo que la app ya no permite
cargar. Se verificó sobre una base nueva: 305 afiliados, 0 incompletos, cada
uno en la zona de su seccional.

### Modales que se mueven

"El modal tiene ubicación fija y creo sería útil poder moverlo al menos en
desktop (aplica a todos los modales)."

`static/modales.js`, 130 líneas, cargado por las ocho plantillas que tienen
modales. Las decisiones que importan:

- **Un solo archivo compartido.** El "aplica a todos" es la parte difícil: con
  el arrastre repetido en cada plantilla, se mueven tres modales y el cuarto no,
  y nadie se entera hasta que alguien lo usa en una demo. `test_modales.py`
  recorre las plantillas, se queda con las que tienen una caja de modal y exige
  que todas carguen el script — una plantilla nueva entra sola a la lista.
- **Delegado en `document`**, no enganchado al abrir: los modales de esta app se
  llenan con innerHTML (el detalle de un trámite, el "Ver" del panel), así que
  cualquier enganche por elemento se perdería en el siguiente repintado.
- **El agarre es el encabezado**, nunca la caja entera: si se moviera al
  arrastrar cualquier parte, no se podría seleccionar texto adentro. Los modales
  sin encabezado (el "Acerca de", el "Ver" del Panel Sindical) se agarran del
  título.
- **Entra entero en la ventana.** La primera versión dejaba asomar solo un
  borde, y arrastrándolo a la derecha la X de cerrar quedaba afuera: el modal
  seguía ahí y no había forma de cerrarlo sin volver a traerlo. Se vio en el
  navegador, no razonándolo.
- **La posición se resetea al cerrar** (un `MutationObserver` sobre la clase del
  fondo). Si quedara guardada, quien lo dejó en un costado lo abre la próxima
  vez ahí y no entiende por qué "apareció raro".
- **Solo con mouse y pantalla ancha** (`(min-width: 700px) and (pointer: fine)`,
  la misma condición en el script y en el cursor de marca.css). En un teléfono
  el modal es una hoja pegada al borde inferior: moverla no tiene sentido y
  competiría con el scroll del contenido.
- `.modal-recibo-card` NO está en la lista de cajas y hay un test que lo
  verifica: es una tarjeta de contenido ADENTRO de un modal, y si entrara,
  `closest()` la encontraría primero y el arrastre movería el contenido en vez
  de la ventana.

No toca el HTML de ninguna plantilla: si el archivo no carga, los modales
siguen funcionando como siempre, quietos.

### Verificado

86 archivos de la suite en verde (los 84 de antes más `test_domicilio_obligatorio.py`
y `test_modales.py`), 13 robots de e2e (los 11 de antes más
`e2e/test_robot_modales.py`) y 31 comprobaciones en un Chromium de verdad sobre
la demo cargada desde cero: el asistente de seccional contra Georef y Nominatim
reales (San Martín 850 de Rosario resuelve `exacta`), una dirección inexistente
que cae en `aproximada` y NO deja continuar, el registro de punta a punta con su
domicilio apareciendo después en el perfil, y el arrastre de dos familias de
modal en escritorio y su ausencia en teléfono.

Quedó anotado un defecto **ajeno a este cambio** que apareció corriendo los
robots: `static/dashboard.js` arma el rango de fechas del Panel Sindical con el
reloj del NAVEGADOR (`new Date()`), y el servidor lo valida contra la hora de
Buenos Aires (`dashboard.parsear_filtros` rechaza un `hasta` futuro). Un
dispositivo adelantado respecto de Argentina pide mañana, cada endpoint del
panel devuelve 422 y todos los indicadores quedan en "—" sin ningún aviso. Es
la misma clase de bug que `fechas.py` resolvió en el backend, pero del lado del
cliente.

## Mapa de participación por seccional en Encuestas (2026-09-13)

Pedido de Sd: el mismo mapa que tiene el Panel Sindical, pero en el dashboard
de una encuesta, con burbujas cuyo tamaño sea la cantidad de participantes. Y
un detalle estético propio: que el círculo lleve el logo del sindicato de fondo,
que el BORDE tenga el color de la escala de participación y que al seleccionar
una seccional el RELLENO pase al color de selección del panel (fucsia por
default).

### La burbuja, y por qué cambió también el mapa del Panel

Pidió "la misma estética" que el mapa del Panel **y** el detalle nuevo. Las dos
cosas juntas solo se sostienen de una manera: que la burbuja sea UNA, compartida
por los dos mapas. Si el detalle entrara solo en el mapa nuevo, la frase "la
misma estética" quedaría falsa el mismo día. Así que `MapaMT.burbuja` vive en
`mapa.js`, el CSS en `marca.css`, y el mapa del Panel Sindical pasó a usarla.

Eso obligó a un cambio de fondo en el Panel: sus marcadores eran
`L.circleMarker`, y **un círculo de SVG no puede llevar una imagen adentro** sin
armar un `<pattern>` por marcador. Las burbujas son ahora `divIcon` —HTML, con
el logo como `background-image` en una capa propia para poder atenuarlo—. De
paso se movió lo que el mapa reparte en tres significados:

| | antes (Panel) | ahora (los dos) |
|---|---|---|
| tamaño | cantidad | cantidad |
| **borde** | blanco, o destacado si estaba elegida | **color de la escala** |
| **relleno** | color de la escala | **blanco, o destacado si está elegida** |

El intercambio no es cosmético: el destacado es, por regla del proyecto
(docs/DASHBOARD.md §4.1), EXCLUSIVO de las selecciones activas. Con la escala en
el relleno, el color de un dato y el color de "esto está elegido" competían por
el mismo lugar. Con la escala en el borde, cada cosa tiene el suyo.

Lo que NO cambió: la escala sigue siendo fija de la app (cinco azules) y no la
marca del gremio, el diámetro sigue yendo por raíz cuadrada (lo que el ojo
compara es el área: con tamaño lineal, el doble de gente se ve cuatro veces más
grande) y el mapa sigue siendo el selector.

### De dónde salen los números del mapa nuevo

De la URNA no se puede: guarda los cortes de cada respuesta, así que sabe
cuántas llegaron etiquetadas "Rosario", pero **no a cuántos se les preguntó**.
Sin denominador no hay porcentaje de participación, que es justamente lo que el
color tiene que decir. Así que el mapa sale del **padrón fijado al publicar**
(`EncuestaParticipante`, con su bandera `respondio`), que es la misma fuente del
indicador "Participación" de arriba: los dos números cierran entre sí.

La contra, dicha en la pantalla: el padrón se cruza con `Trabajador`, o sea con
la seccional de HOY, mientras que la urna congela la seccional al responder. Si
alguien se mudó entre una cosa y la otra, la burbuja y la pastilla pueden
diferir en una persona. Es el mismo desfasaje que el encabezado de
`resultados_encuesta.py` ya documenta para todo lo que sale del padrón, y no se
puede evitar sin guardar en el padrón un dato que abriría la puerta a cruzarlo
con la urna -- que es exactamente lo que el módulo no hace.

El color va con escala FIJA de 0 a 100% y no contra el máximo observado (como
sí hace el Panel, donde las métricas son cantidades sin techo natural): una
participación del 70% tiene que verse igual de oscura con el filtro puesto que
sin él.

### Las tres reglas que hereda, sin escribirlas de nuevo

- **Es el selector, así que ignora su propio filtro.** Si lo respetara, tocar
  una burbuja dejaría el mapa con un punto y sin vuelta.
- **Pero NO ignora el filtro impuesto por alcance (N18).** Dejarlo pasar le
  mostraría a un Admin de Seccional, en un mapa, cuánta gente participó en las
  seccionales que no le tocan. Con el recorte impuesto las burbujas además no
  filtran: no hay nada que elegir, igual que la pastilla queda deshabilitada.
- **Tocar una burbuja llama al MISMO `alternar('seccional', ...)` que la
  pastilla.** No hay un segundo estado de selección que se pueda desincronizar:
  se toca la burbuja y se prende la pastilla, porque son la misma cosa.

Y una que no hereda sino que decide: una seccional **sin nadie en el padrón de
esa encuesta no aparece**. Cero de cero no es 0% de participación, es una
encuesta que no le llegó; dibujarla apagada diría algo que no pasó. Las que sí
participaron pero no están ubicadas se nombran abajo del mapa, con sus números,
para que los totales cierren.

### Un solo idioma de selección por pantalla

El dashboard de encuestas usaba el color de APOYO de la marca para las
selecciones (pastillas elegidas, rango del calendario) y el Panel Sindical usa
el destacado. Con el mapa nuevo eso se volvía visible en la misma pantalla: al
tocar una burbuja quedaba fucsia y su pastilla verde, para la misma cosa. Así
que la pantalla de Encuestas pasó a usar el destacado en sus estados de
selección, que es lo que `Sindicato.color_destacado` significa desde que existe
("SOLO selecciones/filtros activos del dashboard"). El cromo suave de la marca
(`--enc-suave`/`--enc-borde`: el aviso de umbral, las notas del cruce) se quedó
donde estaba, con dos variables nuevas (`--sel-suave`/`--sel-borde`) para lo que
sí es selección: un aviso pintado del color de las selecciones diría que está
seleccionado.

### El globo que se iba solo

Primer intento: el globo (popup) se abría al tocar la burbuja. Pero tocar una
burbuja recarga el tablero, y el repintado destruye los marcadores con su globo
adentro: se abría y se cerraba en el mismo clic, justo cuando la persona quería
leer los números de la seccional que acababa de elegir. Ahora el globo se abre
al pasar el mouse, el clic filtra, y cuál está abierto se recuerda entre
repintados. Se encontró mirando la pantalla, no razonándolo.

### Verificado

15 comprobaciones en un Chromium de verdad sobre la demo cargada de cero
(burbujas de tamaños distintos, el logo adentro, los bordes con tres tonos de la
escala, el relleno fucsia al seleccionar, la pastilla que se prende sola, el
tablero que se recalcula, y el mapa del Panel dibujando las mismas burbujas),
10 tests nuevos en `test_encuesta_mapa.py` (participación por seccional,
aislamiento con el mismo CUIL en dos gremios, N18, sin ubicar, sin corte de
seccional, y que el mapa siga viajando cuando el umbral esconde las preguntas)
y dos robots de e2e, el del Panel actualizado a las burbujas nuevas y uno nuevo
para el mapa de la encuesta.

## El Panel Sindical en blanco: la fecha la ponía el navegador (2026-09-13)

Apareció corriendo los robots de e2e, no en producción: `test_humo_dashboard`
fallaba porque `#v-recibos` se quedaba en "—". El robot estaba bien; el panel
estaba mal.

**Qué pasaba.** `static/dashboard.js` armaba su "hoy" con `new Date()` —el
reloj del DISPOSITIVO— y de esa constante cuelga todo el rango del panel: el
período por default, los presets, el tope del calendario y la validación de la
URL. Del otro lado, `dashboard.parsear_filtros` valida contra la hora de
Buenos Aires (`fechas.hoy()`) y **rechaza un `hasta` futuro**. Cualquier
dispositivo adelantado respecto de Argentina pedía "mañana", los nueve
endpoints del panel devolvían **422**, y el JS se comía el error en un `catch`
que solo sacaba la clase "cargando": los indicadores quedaban en "—" para
siempre, sin un cartel, sin nada en pantalla. Parecía que no había datos.

A quién le pasa: a cualquiera con el dispositivo en un huso al este de
Argentina, a quien tenga el reloj mal puesto, y a todos entre las 21 y la
medianoche si el dispositivo está en UTC. Silencioso, que es lo peor: nadie
reporta "me dio 422", reportan "el panel no anda".

**Es el mismo defecto que `fechas.py` arregló en el backend el 2026-09-11**
(Render corre en UTC, `date.today()` cambia de día a las 21:00 de Argentina),
pero del lado del cliente. La regla vale para los dos lados: **la fecha la
decide el servidor**.

### El arreglo

La página ya la renderiza el servidor, así que la fecha viaja con ella:
`data-hoy` en el `<main>` (de `fechas.hoy_texto()`), y `HOY` sale de ahí. Una
sola línea de JS cambia y con ella el rango entero, los presets, el calendario
y la guarda de la URL. Queda un `new Date()` de respaldo por si la plantilla no
manda el dato —ahí vuelve el problema viejo, pero es mejor que un panel que no
arranca—, y un test cuenta los `new Date()` del código (sin comentarios) para
que no se cuele otro.

### Y la red, que importa más que el arreglo

El bug era invisible, y eso es lo que lo hizo durar. Ahora el `detail` que
manda el servidor se lee y se muestra: en un cartel ámbar arriba de los KPIs
—donde están los filtros que hay que corregir— y en el error de cada panel. Se
probó con el caso que el JS SÍ deja pasar: un rango de más de 366 días, que el
servidor rechaza y que antes también dejaba la pantalla muda. Ahora dice "El
rango máximo es de 366 días".

Los KPIs no son un `[data-panel]`, así que su error no se veía en ningún lado:
por eso el cartel es global y no solo por panel.

### Verificado

En un Chromium con el huso horario de **Kiritimati (UTC+14)**, que hoy es un
día más que Buenos Aires: el navegador cree que es el 14 y el servidor dice el
13. Con el arreglo, ningún endpoint rechazado y los indicadores con datos; y
pidiendo a mano lo que el panel viejo habría pedido con ese reloj, el servidor
contesta 422 "'hasta' no puede ser una fecha futura" — o sea que el bug era
exactamente ese. Más dos tests en `test_dashboard.py`: que la página le dé al
navegador la fecha del servidor, y que un rango rechazado diga por qué y la
pantalla tenga dónde decirlo.

## Encabezado normalizado en toda la suite (2026-09-13)

Pedido de Sd: "en todas las pantallas tenemos el logo del sindicato y el de
Colm3na, además en algunas el nombre del sindicato en texto y también en
algunas el título de la pantalla". Antes de proponer nada se relevaron las
doce pantallas leyendo el CSS de cada plantilla, con capturas de la app
corriendo (La Bancaria, con un logo de demo cargado para el relevamiento).
**Ninguna regla se repetía dos veces seguidas:**

- **El orden se daba vuelta**: en las portadas iba sindicato → Colm3na; en
  los paneles internos, Colm3na → sindicato. Dos pantallas seguidas del
  mismo recorrido.
- **Cuatro medidas del mismo logo**: `76×76` (portadas), `76×220` (paneles),
  `61×170` (Panel Sindical), `46×46` (Notificaciones). En la caja cuadrada
  un logo horizontal --el caso típico de un sindicato-- entraba escalado a
  76px de ancho e ilegible; dos pantallas después ocupaba un tercio del
  ancho de la ventana.
- **Colm3na aparecía en 6 de 12 pantallas**, y en la portada del afiliado se
  la veía MÁS GRANDE que el logo del gremio, que es de quien es la app.
- **El nombre del sindicato se decía dos veces**: en las portadas iba en
  texto al lado de un logo que ya lo dice (y el Panel Sindical llegaba a
  poner "La Bancaria · Mi Trabajo" debajo del logo de La Bancaria); en los
  paneles, en cambio, era excluyente (o el logo o el nombre).
- **El título también**: "Panel de administración" y "Notificaciones"
  estaban en el encabezado y otra vez como título del cuerpo.

Se le presentaron a Sd tres opciones, cada una aplicada sobre el DOM real de
cada pantalla (no sobre una maqueta) y fotografiada: **A** una sola franja
con "operado por" a la derecha; **B** encabezado solo del sindicato y
Colm3na al pie; **C** cinta de plataforma + encabezado del sindicato. Eligió
la **C con dos cambios**: la colmena a la DERECHA de la cinta, y el texto
"Mi Trabajo" borrado del encabezado.

**Cómo quedó.** `templates/_encabezado.html` + `static/encabezado.css`:

    CINTA   [ rol del panel ]                          [ Colm3na ]
    BARRA   [ logo del sindicato ]                     [ pantalla ]

- La cinta del **afiliado va sin texto de rol**: ahí la plataforma firma con
  el logo, no con la palabra. En las otras tres apps lleva el rol.
- El logo del sindicato va con **altura fija (52px; 38 en mobile) y ancho
  libre** hasta 300px. Ese es el fix real del logo ilegible: el problema no
  era el tamaño sino la caja cuadrada.
- **El nombre del sindicato en texto solo si no hay logo cargado**, y
  entonces ES el logotipo (condensada sobre un filo de acento, no un
  cuadrito de iniciales).
- El **título de la pantalla se dice una sola vez**: salió el `<h1>`
  "Notificaciones" del cuerpo, el kicker "Panel de administración" de la
  portada del admin, el de empleador y el de plataforma. En los paneles con
  pestañas lo escribe el JS al cambiar de pestaña (verificado a mano en las
  tres: trabajador, admin y plataforma), así el encabezado dice siempre
  dónde estás y no una pestaña fija que dejó de ser cierta.

**Por qué el CSS no fue a `marca.css`.** Primer intento: el bloque adentro
de `marca.css`. La app del trabajador quedó con la colmena a tamaño natural
ocupando la pantalla entera. Causa: **`trabajador.html` y `empresa.html` NO
cargan `marca.css`** (lo dicen en su propio comentario: tienen su CSS
propio; un grep de "marca.css" las listaba igual porque el nombre aparece en
esos comentarios). De ahí `static/encabezado.css`, que carga **el propio
parcial** con un `<link>` en el cuerpo: así una pantalla nueva no puede
quedarse sin el estilo por olvido, y ninguna var() se da por sentada (todas
llevan valor de respaldo, y la condensada se declara también ahí).

**Lo que se conservó:** el cromo "Hilo" de admin/empresa/plataforma (degradé
+ grano + filo ámbar) pasó de `header` a `.marca-barra`, con el filo en
`.marca-enc` para que recorra las dos franjas; el degradé propio del Panel
Sindical y el de Resultados de encuesta, con su ancho de 1280/1180px; la
fecha del rango del Panel Sindical (`enc_fecha`, con los mismos ids que
espera `dashboard.js`); y el "Volver" de Notificaciones, Convenio y
Resultados (`enc_volver`).

**Fuera del sistema, a propósito:** los tres ingresos (ahí el logo grande de
plataforma ES la identidad de la pantalla) y las herramientas internas del
equipo (`/entornos`, su PIN, el informe de carga y el detalle de test): no
tienen sindicato y no son pantallas de la suite.

**Nota de proceso.** El relevamiento y las tres opciones se hicieron sobre
una copia local que estaba **90 commits atrás** de `origin/main` (no se
había traído lo de georreferenciación, encuestas y entornos). Al ir a subir
la versión, `git fetch` lo mostró: `origin/main` tenía Admin 0.41.02 y la
copia local 0.29.06. Se guardó el trabajo en una rama, se actualizó `main` y
el cherry-pick entró limpio --los once bloques de encabezado seguían
idénticos allá--, más `encuesta_resultados.html`, que es la pantalla nueva
que sí pertenece a la suite. Confirma la regla de FLUJO.md de mirar
`origin/main:version.py` ANTES de escribir el número: esta vez avisó de algo
bastante más grande que un número.

## "Mi Trabajo" sale de la interfaz: la plataforma es Colm3na (2026-09-13)

Pedido de Sd el mismo día que el encabezado normalizado, y por el mismo
motivo: el nombre viejo del producto quedaba suelto por todos lados aunque
la marca --logo, manifest de la PWA, ícono del celular-- ya dijera Colm3na.

Qué cambió, todo lo que ve una persona:

- **Los `<title>`**, con el patrón que las pantallas nuevas ya usaban:
  `<pantalla> — {{ sindicato }}` donde hay sindicato ("Revisá tu recibo —
  La Bancaria", "Panel de administración — La Bancaria"), y
  `Colm3na — <pantalla>` donde no lo hay (los tres ingresos, el selector de
  sindicato, plataforma, verificación de credencial). Es la misma regla del
  encabezado: si la pantalla es de un gremio, manda el gremio.
- **La banda MRZ** de los cuatro ingresos: `MITRABAJO<<TRABAJADOR<<ACCESO`
  pasó a `COLM3NA<<...`, con dos `<` más para conservar el largo (es un
  adorno de documento: si se acorta, se nota).
- **`alt="Mi Trabajo"`** en los ocho logos de plataforma → `alt="Colm3na"`.
- **Textos**: "Es la marca de «Mi Trabajo» en sí" y "Logo y colores de Mi
  Trabajo" (panel de plataforma), "Verificado por Mi Trabajo contra los
  datos de {sindicato}" (verificación pública de credencial), el título por
  defecto de una notificación push (`sw.js`) y el título de la app FastAPI
  (que se ve en `/docs`).

**Dos cosas que aparecieron al hacerlo:**

1. **La demo anónima tomaba prestado un sindicato.** `GET /` pasaba
   `db.nombre_sindicato()` --el PRIMERO de la base-- a una pantalla que su
   propio comentario describe como "sin sindicato real". Con el encabezado
   viejo pasaba medio inadvertido; con el nuevo, el nombre de un gremio
   cualquiera quedaba grande en la barra y, desde este cambio, también en la
   pestaña del navegador (en la base local: "ZZZ Medición Dashboard"). Ahora
   va vacío y el encabezado firma con el logo de Colm3na.
2. **Colm3na aparecía dos veces** donde la marca principal ES la plataforma
   (ese mismo `/`, y el panel de plataforma): el logo grande en la barra y
   otra vez chiquito en la cinta. La cinta ya no lo repite ahí, y si además
   no hay rol que mostrar --la demo anónima-- directamente no se dibuja, en
   vez de dejar una franja oscura vacía.

**Logo del sindicato +20%** (pedido de Sd en el mismo bloque): 52→62 px de
alto en escritorio (ancho libre hasta 360) y 38→46 en móvil (hasta 192). El
logotipo tipográfico, el que se usa cuando el sindicato no cargó logo, creció
igual (30→36 y 22→26) para que las dos formas del mismo lugar sigan pesando
lo mismo.

Lo que NO se tocó: `CLAUDE.md`, `README`, docstrings y comentarios de código
siguen diciendo "Mi Trabajo" donde hablan del producto. Es documentación
interna, no interfaz.

## Costo en dólares de cada llamada a la IA, y cambiar de modelo desde el panel (2026-09-13)

Pedido de Sd sobre la solapa "Uso de IA" de `/plataforma`: que cada fila
diga **cuánto costó en dólares** (tokens por el precio de ese modelo), cuánto
**tardó** y a qué hora se hizo; y poder **cambiar de modelo** por uno más caro
o más barato y **hacer pruebas**.

**Lo que había.** `UsoIA` guardaba sindicato, CUIL, tipo, modelo, tokens de
entrada y de salida y la fecha al minuto — y nada más. El comentario de la
tabla decía, textual, "tokens crudos, sin precio -- cambia según el plan/
modelo": el precio se había dejado afuera a propósito. Los modelos eran tres
constantes fijas en tres módulos (`extractor.MODELO`,
`rag.MODELO_RESPUESTA`, `asistente.MODELO`).

**Dos decisiones de Sd, preguntadas antes de escribir código:**

1. **Selector + banco de pruebas**, no uno de los dos. El selector solo dice
   cuánto sale cada modelo; lo que decide si conviene bajar de modelo es
   leer el MISMO recibo con dos modelos y comparar. Un listado de consumo
   nunca puede contestar eso, porque cada fila es un recibo distinto.
2. **El listado sigue con los tres tipos de hoy** (recibo, aportes,
   aprendizaje). Se le ofreció sumar el bot del convenio y el Asistente, que
   hoy no registran en `UsoIA` —y el convenio es el que corre en
   `claude-opus-5`, el más caro por token— y la respuesta fue que no. Queda
   dicho para que no se lea como olvido: **el total de la pantalla es el
   gasto de la lectura de recibos, no el gasto de IA de toda la plataforma.**

### El precio se congela, el costo se deriva

La columna nueva de `UsoIA` no es `costo_usd`: son `precio_entrada` y
`precio_salida`, los dólares por millón de tokens que regían **en el momento
de la llamada**. El costo se calcula al mostrarlo. Es el mismo criterio que
"se guardan hechos, no derivados" de las validaciones de Trámites (fecha de
afiliación, no antigüedad): el precio es un hecho de ese día, el costo es una
multiplicación. La consecuencia práctica es la que importa: **actualizar la
lista de precios no reescribe el gasto de los meses anteriores**, y el número
sigue siendo re-derivable y auditable años después.

El precio lo copia `db.registrar_uso_ia()` adentro, no se lo pasa quien
llama: así ningún punto de registro puede olvidarse de congelarlo.

Las filas anteriores a la migración quedan en 0, que **no es "salió gratis"**:
la pantalla las muestra estimadas con los precios de hoy, en bastardilla y
con asterisco, y el pie de la tabla lo explica. Lo mismo para un modelo que
no está en el catálogo (una fila vieja de un modelo retirado): "—", nunca
"US$ 0,00". La diferencia entre "no sé" y "cero" es la única que importa en
una pantalla de costos.

`precios_ia.py` es el catálogo y las cuentas, módulo puro (no importa `db`),
con los precios en `data/precios_ia.json`. **A diferencia de
`render_planes.py`, estos precios se copian a mano**: no hay una página de
Anthropic que se pueda leer con un script sin inventar. Por eso el archivo
guarda `fuente` y `leido`, y la pantalla muestra la fecha de lectura al pie —
un precio sin fecha no se puede auditar. Al 2026-06-24: Opus 5 US$ 5/25,
Sonnet 4.6 US$ 3/15, Sonnet 5 US$ 2/10, Haiku 4.5 US$ 1/5 por millón.
No contempla descuentos de cache ni Batch: el extractor no usa ninguno de los
dos, así que para lo que hoy se registra el número es el real.

### La duración se mide alrededor de la llamada, no del request

`extractor._uso()` recibe los milisegundos medidos con `perf_counter()`
**pegados al `client.messages.create`** y nada más. Pasar un PDF a imagen
tarda lo mismo con cualquier modelo; metido adentro, comparar dos modelos en
el banco de pruebas diría cualquier cosa.

### Cambiar de modelo

Tres columnas nuevas en `ConfiguracionPlataforma` (`modelo_recibos`,
`modelo_convenio`, `modelo_asistente`). **Vacío significa "el que está
escrito en el módulo"**, no "ninguno": el default sigue viviendo en el
código, en un solo lugar, y la configuración solo existe para apartarse de
él. `db.modelo_ia(uso)` resuelve una cosa o la otra, y se lee **en cada
llamada** — Render corre un worker por núcleo, así que una variable en
memoria quedaría distinta en cada uno.

Cómo llega el modelo a cada módulo, y por qué de dos formas distintas:
`extractor.py` **no importa `db`** (es el único de los tres que no lo hace, y
conviene que siga así), entonces `main` le pasa el modelo como tercer
argumento a `extraer`/`extraer_aportes`. `rag.py` y `asistente.py` ya
importan `db` y lo leen ellos. En el Asistente se resuelve **una vez por
pregunta** y no por vuelta del bucle: cambiar de modelo en el medio tiraría
el cache del prompt de sistema y mezclaría dos modelos en una respuesta.

`db.set_modelos_ia()` **ignora** cualquier id que no esté en el catálogo y
deja el uso como estaba. Un id mal escrito no falla en el panel: falla con un
400 de la API en la pantalla del trabajador que sube el recibo, que es el
peor lugar posible para enterarse.

Dos cosas que quedaron atadas al mismo hilo:
`chequeo.py --api` ahora prueba **el modelo elegido** y no uno fijo (si
alguien elige uno que la cuenta no puede usar, el autodiagnóstico tiene que
enterarse ahí), y `probar_asistente.py` dejó de tener sus propios
`PRECIO_ENTRADA`/`PRECIO_SALIDA` escritos a mano — usa el catálogo, y su
informe nombra el modelo que de verdad corrió. Con dos listas de precios en
el repo, una de las dos envejece sin que nadie lo note.

Lo que **no** cambia con el selector: el OCR de un convenio escaneado
(`rag.py` usa `extractor.MODELO` al indexar) sigue con el modelo de origen.
Es una operación puntual del alta de un convenio, no del uso diario, y la
pantalla lo aclara para que no se lea como un olvido.

### El banco de pruebas

`POST /plataforma/probar-modelos`: un archivo, dos a cuatro modelos, y una
tabla con una columna por modelo — costo, tiempo, tokens, y qué leyó cada
uno. Tres decisiones:

- **En paralelo** (`asyncio.gather` sobre `run_in_threadpool`). Van a la
  misma API y no se estorban; en serie, cuatro modelos serían casi un minuto
  colgado del navegador, con riesgo de corte del proxy.
- **Cada lectura se registra en `UsoIA` con tipo `"prueba"`** y sin
  sindicato. Es gasto real: si no se registrara, el total de la pantalla
  dejaría de ser el gasto real justo por usar la pantalla. Filtrable aparte
  para que no ensucie el consumo de producción.
- **Un modelo que falla no tumba la comparación** (`return_exceptions=True`):
  vuelve con su error al lado de los que sí contestaron, que es justo lo que
  hay que ver. El error va crudo a la vista — lo lee quien administra la
  plataforma, y "modelo inexistente" y "sin cuota" se arreglan de maneras muy
  distintas.

`extractor.resumen_comparable(tipo, datos)` decide QUÉ se compara: período,
formato, CUIL, CUIT del empleador, líneas, aportes, los tres totales
impresos y la confianza (o, en un comprobante de ARCA, CUIL, desde, hasta,
meses leídos y meses con algo impago). Vive en `extractor.py`, al lado de los
dos `ESQUEMA`, porque es conocimiento de la forma de lo que devuelve el
modelo: si mañana cambia un campo del esquema, el resumen que lo compara está
en la misma pantalla. Lo que difiere del primer modelo que contestó sale en
rojo, y el JSON completo de cada lectura queda a un clic — la pantalla dice
que coincidir no prueba que esté bien, prueba que leyeron lo mismo.

### La pantalla

La solapa se abrió en **tres sub-pestañas** con namespace propio
(`.ia-subtab`, mismo criterio que `.enc-subtab`): Consumo y costo, Modelos,
Banco de pruebas.

Los totales (llamadas, costo total, promedio por llamada, tiempo mediano,
tokens) y el **desglose por modelo** se calculan **en el navegador, sobre las
filas visibles**, para que acompañen a los filtros: mirar cuánto sale un
modelo con el filtro de un sindicato puesto y que el total siguiera siendo el
global sería peor que no tenerlo. No hay lógica duplicada: el costo DE CADA
FILA lo calcula el servidor —el único que sabe qué precio tenía congelado esa
llamada— y el JS solo suma números ya hechos. El promedio se divide por las
llamadas **con costo conocido** y no por todas: con las viejas adentro daría
un promedio más bajo que el real.

El desglose por modelo es la tabla que contesta la pregunta del sprint. En la
prueba con datos sintéticos: Sonnet 4.6, US$ 0,0148 y 8,6 s por llamada;
Haiku 4.5, US$ 0,0043 y 5,6 s. Tres veces y media más barato y más rápido —
si lee bien, que es lo que dice el banco de pruebas y no esta tabla.

Las dos tablas (nueve columnas la de detalle) van dentro de `.tabla-ancha`,
que se desliza sola en un teléfono en vez de desbordar la página.

### El mock no cuenta como una llamada (mismo día, apenas desplegado)

Sd probó en Pruebas y avisó: "todos tardaron 15 seg" y "ninguno muestra los
tokens". Era `MOCK_EXTRACTOR=1`, que había quedado prendido en
`mitrabajo-pruebas` desde la campaña de tests de carga (`carga/README.md`
paso 1). Con el mock, `extraer()` no llama a la API: duerme
`MOCK_EXTRACTOR_LATENCIA` (15 s por default) y devuelve cero tokens.

No era un error del panel, pero el panel se prestó: mostraba 15,0 s clavados
en cada fila como si fueran una medición. Tres cambios:
`extractor._uso_mock` devuelve `duracion_ms=0` (el sleep no es una
medición); `db._uso_ia_fila` ignora la duración guardada de cualquier fila
con modelo `mock`, así las que ya están en Pruebas dejan de contaminar el
tiempo mediano sin migrar nada; y el modelo se nombra entero,
"mock — no hubo llamada a la API", para que una fila sin tokens ni costo se
explique sola. El costo ya salía "—" —`mock` no está en el catálogo de
precios a propósito— y los agregados ya ignoraban lo que no tiene costo, así
que el promedio nunca estuvo mal.

### El 502 y el JSON cortado: dos síntomas, una sola causa real

Probando el banco en Pruebas aparecieron dos cosas seguidas. La primera fue
un "el servidor contestó 502", y la primera explicación que di fue **la
equivocada**: supuse que `extraer()` prepara el archivo adentro, así que N
modelos en paralelo lanzaban N conversiones del mismo PDF (poppler a 150
dpi + la imagen en RAM + el base64, todo por N) y tumbaban el worker, que en
Pruebas es medio núcleo y 512 MB.

Los logs de Render lo desmintieron. Cero `SIGKILL`, cero `Out of memory`, y
los cuatro 502 del día (18:30:22, 18:30:32, 18:31:27, 18:31:35 UTC) caen
exactamente sobre dos `Instance ... restarted` a las 18:30:40 y 18:31:41 --
dos de ellos con `responseTimeMS=1` y `260`, o sea que la app no estaba, no
que tardó. Eran los reinicios que dispara **cambiar una variable de
entorno**: Sd estaba sacando `MOCK_EXTRACTOR` justo en esa ventana. Nada que
ver con el código. Queda anotado porque la moraleja es cara: sobre un
entorno desplegado, la hipótesis se confirma con el log antes de contarla
como causa.

El cambio de `preparar_imagen()` quedó igual, pero por lo que de verdad es:
multiplicar por N la única parte cara en CPU y memoria del camino no tiene
sentido. La ruta prepara el archivo una vez y se lo pasa a las N llamadas,
que comparten la MISMA cadena y solo esperan en la red. De paso, un PDF
ilegible falla al prepararlo, antes de gastar un crédito, en vez de fallar N
veces adentro de la API.

**La segunda sí era un defecto, y de los caros.** Con cuatro modelos, Opus 5
y Sonnet 5 volvieron con `JSONDecodeError: Unterminated string`: el JSON
venía cortado a la mitad. Los dos que sí anduvieron gastaron 1.790 y 1.744
tokens de salida contra un `max_tokens` de **2.000** -- el modelo que corre
en producción ya pasaba al 89% del tope, así que un recibo un poco más largo
se cortaba igual, con Sonnet 4.6 y sin que nadie se enterara de por qué.
Opus 5 y Sonnet 5 lo cruzaron primero porque **razonan por default** y ese
razonamiento sale del mismo presupuesto que el JSON.

Cuatro cambios: `MAX_TOKENS` a 8.000 (el tope no se paga, se paga lo
generado); `effort: low` SOLO para los dos que razonan
(`MODELOS_QUE_RAZONAN`), dejando intacta la llamada de los que no -- uno de
ellos es el que hoy corre en producción y no se cambia a ciegas lo que anda;
`_parsear()` mira `stop_reason` y explica que se cortó, en vez de tirar un
`JSONDecodeError` que no dice nada; y `ErrorLectura` se lleva el `uso`
adentro para que **una lectura que falló al interpretarse no pierda lo que
costó** -- esas dos llamadas se pagaron y no figuraban en ninguna tabla, que
es exactamente lo que un panel de costos no puede hacer.

Queda dicho para la próxima: en este proyecto el paralelismo está para
esperar en la red, no para hacer cuentas; y un `max_tokens` que el trabajo
real roza al 89% no es un tope, es una bomba de tiempo.

### Comparar los totales no alcanza: la tabla línea por línea

La primera corrida con los cuatro modelos andando dio el resultado que
justifica todo el módulo. Mismo recibo, en paralelo: período, formato, CUIL,
17 líneas, remuneraciones, descuentos, neto y confianza **idénticos en los
cuatro**. Y una sola celda distinta: "Aportes del trabajador", 4 / 5 / 4 / 6.

Esa celda no es descriptiva. `tipo: "aporte_trabajador"` alimenta
`retencion_sindical` (validador.py), que es la base del tope del 2% del art.
133 --la advertencia de retención en exceso que ve el afiliado-- y del número
que el afiliado le manda al sindicato como prueba de afiliado cotizante (art.
21 bis). Una línea solo mueve ese número si además matchea un concepto con
`categoria_sindical` de convenio o afiliación, así que el impacto es
condicional; pero es una cifra con peso legal, no un contador.

El problema era que la pantalla mostraba el CONTEO y no CUÁLES líneas, así
que para saber quién tenía razón había que abrir dos JSON y leerlos a mano.
`extractor.comparar_lineas()` arma ahora la tabla: una fila por línea
--código, descripción, importe-- y una columna por modelo con cómo clasificó
esa línea, en rojo lo que difiere del primero. Arriba, el número que
importa: "2 de 17 líneas se leyeron distinto". Con un tilde para ver solo
esas.

**Las líneas se emparejan por código (o descripción) normalizado, nunca por
posición.** Si un modelo se saltea una línea, por posición quedaría todo lo
que sigue corrido y la comparación sería un muro de rojo que no dice nada; y
un modelo escribe "JUB." donde otro escribe "JUB". Un código repetido en el
mismo recibo tampoco pisa al anterior.

**Y el CUIT con guiones dejó de ser una diferencia.** En esa misma corrida,
Sonnet 5 devolvió `30-44464097-5` donde los otros tres devolvieron
`30444640975`. Es el mismo CUIT: la app lo normaliza en los cuatro lugares
donde lo usa (`validador.validar` antes de matchear conceptos por empleador,
`cuil_no_coincide`, `dashboard.campos_analiticos` y las rutas de `main`).
Marcarlo en rojo era gritar por algo que no cambia nada, y el rojo pierde
valor si salta por cosmética. Ahora `_dato()` lleva un campo `comparar`
aparte del que se muestra: se compara el número, se muestra lo que devolvió
el modelo.

De la misma corrida, dos datos para el archivo. El costo por recibo fue Opus
5 US$ 0,0695, Sonnet 4.6 US$ 0,0382, Sonnet 5 US$ 0,0295 y Haiku 4.5
US$ 0,0123; los tiempos, 15,7 / 27,4 / 14,4 / 16,5 s, con Sonnet 4.6 y Haiku
repitiendo el mismo número en dos corridas distintas. O sea que **el modelo
que corre en producción es el más lento de los cuatro y el segundo más
caro**, y Sonnet 5 le gana en las dos cosas leyendo igual. Y un detalle que
no se ve en la lista de precios: la MISMA imagen mide 5.458 tokens de
entrada para Opus 5 y Sonnet 5 y 3.596 para Sonnet 4.6 y Haiku --dos
familias de tokenizador--, así que un precio por token más barato no
garantiza una llamada más barata.

### El primer recibo de verdad, y lo que encontró

La tabla línea por línea se estrenó con un recibo real y devolvió tres
divergencias, las tres del mismo modelo:

1. **Un dígito mal leído en el código.** Haiku leyó `128-001` donde los otros
   tres leyeron `126-001` -- misma descripción (puntuada distinto: "TITULO
   UNIV/TERC.LAUDO15/91" contra "TITULO UNIV./TERC LAUDO15/91") y el mismo
   importe, 892. En este proyecto el código es la clave con la que
   `validador.matchear` busca el concepto en el catálogo del sindicato; si no
   da, cae a la descripción normalizada, así que el daño depende de que el
   catálogo tenga el alias. Lo que no depende de nada es el otro efecto: un
   código fantasma se propone como concepto nuevo en Aprendizaje.
   Sd puso el error en escala en el mismo momento: **el código no es una
   clave confiable entre empleadores, porque cada empleador le pone el que
   quiere** -- solo pesa mirando recibos de uno solo. Queda anotado en
   BACKLOG.md para la V2 del motor.
2. **PAMI clasificado como jubilación.** `38-001 APORTE PERSONAL I.N.S.S.J.Y
   P.` es el aporte de la Ley 19.032; los otros tres le pusieron
   `categoria_universal: "pami"` y Haiku, `"jubilacion"`. Esa categoría es la
   RED DE SEGURIDAD de `validador.matchear`: solo entra en juego cuando la
   línea no matcheó por código ni por descripción, y ahí matchea contra el
   concepto genérico. O sea que el error pega exactamente en el escenario
   para el que la red existe --un empleador nuevo, sin catálogo curado-- y el
   resultado sería validar el aporte de PAMI (3%) contra la fórmula de
   jubilación (11%): una discrepancia inventada en la pantalla del afiliado.
3. **Un seguro obligatorio contado como aporte.** `44-001 SEGURO OBLIGATORIO
   - DGI`, $3,80: `otro` para los tres, `aporte_trabajador` para Haiku.

Los otros tres modelos coincidieron en TODO. Con eso, Haiku queda afuera para
recibos --3,1 veces más barato y 40% más rápido no compensa tres errores de
lectura en un solo recibo-- y la elección queda entre Sonnet 4.6 (el actual)
y Sonnet 5, que en la misma corrida salió 23% más barato y 47% más rápido
leyendo igual.

**Y el hallazgo obligó a arreglar la comparación misma**: emparejando solo
por código, la línea 1 salía como DOS filas ("126-001: no la leyó" para
Haiku, "128-001: no la leyó" para los otros tres) y ninguna de las dos
mostraba el problema real, que es el dígito. Ahora el emparejado va en dos
pasadas --código primero, descripción normalizada después sobre lo que
sobró-- y lo que difiere del renglón se nombra en la celda:
"remuneracion · código 128-001". Un código o un importe distinto es tan
diferencia como una clasificación distinta; si no se nombra, la fila parece
coincidir.

**Tests**: `test_precios_ia.py`, 32 casos. Los cuatro que importan: el precio
congelado no se mueve cuando cambia el catálogo; los defaults de
`precios_ia.USOS` son las constantes de los tres módulos (fail-closed: si
alguien mueve una y no la otra, el panel mostraría "el de origen" al lado del
modelo equivocado); el modelo que elige plataforma es el que de verdad viaja
a la API; y el banco de pruebas registra lo que gasta. Se actualizaron cuatro
tests que simulaban `extraer` con dos argumentos.

## El flujo del recibo, rediseñado (2026-09-13)

Pedido de Sd: "la pantalla de recibos es pobre, los componentes están
dispersos y parecieran no tener un orden". Se relevaron los cuatro pasos con
un recibo REAL del padrón de La Bancaria --se alimentaron las mismas
funciones de render con un `ReciboVerificado.detalle` guardado, sin llamar a
la IA-- y se le presentaron tres opciones para el paso 1 y tres para el 2,
aplicadas sobre el DOM real. Eligió **A y A**, con dos cambios de texto
suyos: "Chequeo **de conceptos**" (no "contra el convenio") y la fase
"**Comparando**" a secas, porque no toda comparación es contra el convenio
--algunas son de ley.

**Paso 1 · Subir el recibo.** Antes: dos bloques sueltos, media pantalla
vacía y ninguna indicación de cómo sacar la foto. Ahora: los tres pasos del
recorrido (foto · lectura · chequeo) con el actual marcado, la tarjeta oscura
de acción, y una guía de tres consejos con su porqué. **La guía no es
decorativa**: una foto cortada, torcida o con brillo es una lectura que sale
mal, y no había nada que lo previniera.

**Dos inputs, no uno.** "Sacar foto" lleva `capture="environment"` (abre la
cámara directo en el celular) y "Subir un PDF" abre el selector de archivos.
Antes había un solo input con `capture`, así que el PDF que manda la empresa
quedaba a un rodeo de distancia. Los dos comparten `archivoElegido()` y
`limpiarElegido()` los vacía a ambos.

**Paso 2 · Mientras lee la IA.** Antes: un documento con un haz y una barra
indeterminada, en un verde (`--agua`) que no es de la marca del sindicato, y
sin decir cuánto llevaba esperando el afiliado --lo único que uno quiere
saber mirando esa pantalla. Ahora: **cronómetro real** con los segundos
corriendo en la monoespaciada tabular, aro que da una vuelta cada 45 s (no
promete un final exacto, que no tenemos: solo muestra que el tiempo corre),
la leyenda "Estamos leyendo tu recibo" y las tres fases, con la activa
latiendo. El intervalo **se limpia solo**: cada tic comprueba que el nodo
del reloj siga en el DOM y, si no está --porque la respuesta llegó y se
reemplazó el contenido--, se cancela. Las dos llamadas (leer y verificar)
usan el mismo componente con distinta leyenda.

**Paso 3 · Confirmar lo leído.** Antes, una lista larga sin jerarquía: "¿leyó
bien mi sueldo?" pesaba lo mismo que el último concepto. Ahora arriba va una
carátula con lo que hace falta para decir "sí, es mi recibo" --período en
grande, empresa y neto impreso-- y recién después los datos en grilla y el
detalle completo. `datoCelda()` marca en rojo lo que no se pudo leer, mismo
criterio que `dato()`.

**Paso 4 · Las diferencias.** Antes: "Encontramos 1 cosa(s) para revisar",
los ✓ y ✗ como caracteres sueltos --se veían de distinto tamaño según la
fuente del sistema-- y el hallazgo, lo único que la persona vino a buscar,
en un bloque gris al final. Ahora el veredicto es la primera pieza y **el
hallazgo va adentro**, con el plural resuelto ("Hay 1 diferencia" / "Hay 3
diferencias"), los tildes como SVG de línea (`IC_OK`, `IC_CRUZ`,
`IC_ALERTA`) y los totales en tarjeta propia con `tabular-nums`, para que
las cifras se alineen en columna.

Detalle que se encontró al implementar: el CSS nuevo usaba `var(--verde)`,
que **no existe en `trabajador.html`** (esta plantilla no carga `marca.css`
y define sus propias variables: el verde acá es `--agua`). Los tildes se
veían negros en vez de verdes. Es el mismo tropiezo del encabezado
normalizado, y por el mismo motivo.



## El cuelgue del Panel Sindical en Pruebas: conexiones, techos y cupo (2026-09-19)

Rama `fix/panel-conexiones`, ocho correcciones (C1 a C8), un commit cada una.
Diagnóstico y plan en `docs/chat/2026-09-19-cuelgue-dashboard-conexiones.md`
(Cowork, 2026-09-19); prompt de trabajo en
`docs/chat/2026-09-19-prompt-code-cuelgue-dashboard.md`.

### Qué pasó

El 2026-09-18, en `mitrabajo-pruebas` con la configuración mínima (web
`0.5c-512mb`, base `0.1c-256mb`, un worker), un solo usuario cambió varias
veces el filtro de empresa del Panel Sindical sin esperar a que pintara la
selección anterior. La app dejó de responder a **todo**, incluso a un login
desde otra sesión. Reiniciar el web service no cambió nada; reiniciar
Postgres lo destrabó. Los logs mostraron cinco `QueuePool limit of size 5
overflow 5 reached, connection timed out, timeout 30.00` en 50 ms, todas desde
`run_in_threadpool`.

### La causa real (la auditoría corrigió al diagnóstico)

El documento rector atribuía el cuelgue a helpers que abrían una segunda
sesión (`_cuits_de_empresas`, `_cuil_de_afiliado`) mientras el endpoint ya
tenía una. **Era cierto, pero solo en `kpis()` y `seccionales_geo()`**: los
demás endpoints arman el WHERE antes de abrir su sesión y no anidaban. Lo que
la reproducción local mostró, trazando cada `checkout` del pool, es que había
un anidamiento peor y más general, que no figuraba en el documento:

- **`db.permisos_efectivos` abría una sesión y, con ella tomada, llamaba a
  `modulos_habilitados`, que abría otra.** Corre en **cada** ruta `/admin/*`
  (vía `exigir_sindicato` → `_exigir_permiso_de_ruta` → `tiene_permiso`), así
  que **cada request del panel retenía dos conexiones desde el primer
  instante**, con o sin filtro. Entró con Áreas V2 (2026-09-11). Con un pool
  de 10 alcanzaban cinco requests en vuelo para trabarlo.
- Con el filtro de empresa o de afiliado, `kpis()` y `seccionales_geo()`
  sumaban un tercer anidamiento; `kpis()` además leía `config_dashboard()` con
  su sesión abierta, y `detalle_notificaciones_grupo` abría una sesión extra por
  cada notificación del grupo.
- Nada tenía techo: `pool_timeout` en su default de 30 s, ni `statement_timeout`
  ni `idle_in_transaction_session_timeout`.
- Cada refresco del panel disparaba 12–13 requests juntos, y abortar el fetch
  solo cancela en el navegador: el servidor termina cada consulta igual.
- Los endpoints son `def` síncronos y comparten el threadpool (40 hilos) con
  toda la app: el panel se los comía y el login quedaba sin hilos.

Reproducción (`test_dashboard_concurrencia.py` contra `main` antes de C1): pool
de 2 sin desborde y 20 refrescos simultáneos → 12 respuestas y **228
excepciones `TimeoutError` de pool en 81 s**, con o sin filtro de empresa. Con
un pool de N y N requests, `serie-recibos` sin ningún filtro ya fallaba: eso
fue lo que delató a `permisos_efectivos`.

### Qué se cambió

- **C1 · una conexión por request.** `permisos_efectivos` lee los módulos con
  su propia sesión. `dashboard._resolver(sid, f)` traduce empresas y afiliado a
  CUITs/CUIL **una vez, antes de abrir la sesión del endpoint**, y los `_sql_*`
  solo leen `f["cuits"]` / `f["cuil_af"]` (idempotente, muta `f` en el lugar).
  Los helpers viejos se borraron. `kpis` lee la config antes de abrir su
  sesión; el destino legible de las notificaciones se resuelve con la sesión
  ya cerrada. Test: 42 pedidos (con y sin filtro de empresa y de afiliado, el
  detalle y los guardas) no superan 1 conexión tomada a la vez; contra el
  código anterior los 42 tomaban 2. Se eligió resolver en `_resolver` y no
  pasar la sesión a cada helper porque no cambia ninguna firma pública y
  `parsear_filtros` sigue siendo puro.
- **C2 · techos.** `pool_timeout=5`, `statement_timeout=15 s`,
  `idle_in_transaction_session_timeout=30 s`; pool y timeouts por variable de
  entorno (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`,
  `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_TX_TIMEOUT_MS`). Un pool agotado
  responde 503 JSON con `Retry-After` (`E-SERVIDOR-01`); una consulta cortada
  por `statement_timeout` responde 503 (`E-SERVIDOR-02`, sale de manejar el
  `QueryCanceled` de psycopg: sin eso el techo habría vuelto un 500 genérico).
  Alembic usa `db.engine_para_migraciones()`: **sin** los techos de la app (un
  `ALTER COLUMN TYPE` sobre una tabla grande pasa de 15 s) y **con**
  `lock_timeout=5 s`. El valor de 15 s se fijó midiendo: la consulta más pesada
  (`limites_bruto`, `percentile_cont` sobre 50.000 recibos) tarda 28–34 ms con
  CPU completa (105 ms en frío), el peor endpoint 100 ms.
- **C3 · cupo.** `BoundedSemaphore` por proceso (`DASHBOARD_CUPO`, default 4;
  espera `DASHBOARD_CUPO_ESPERA`, default 2 s) alrededor de los endpoints de
  agregados y el explorador. Sin lugar → 503 `E-SERVIDOR-03` con "El panel está
  ocupado, reintentá en unos segundos.". Se toma **después** de la sesión y de
  validar los filtros. Quedan afuera el detalle, `/filtros`, el buscador de
  afiliados y el asistente. Limitación del test: `TestClient` arma un event
  loop (y un threadpool) por cliente, así que no reproduce que los 40 hilos
  sean compartidos; prueba el mecanismo que evita llegar a eso.
- **C4 · front.** `refrescar()` sale en una cola de a 4 (`enCola`,
  `MAX_EN_VUELO`), los contadores de pestañas inactivas se piden **después**
  de los paneles, debounce de 250 → 400 ms, y una tarea que espera turno en
  una ronda abortada no arranca. **Agregado que no estaba en el plan:**
  `pedir()` reintenta hasta dos veces un 503 con espera corta (700 y 1500 ms):
  con el cupo en 4, cambiar filtros rápido choca con las consultas de la ronda
  anterior que el servidor todavía está terminando, y sin reintento eso dejaba
  paneles en error. Verificado en el navegador real con el tenant de 50.000
  recibos: pico de **4** pedidos en vuelo; una ráfaga de 4 cambios dentro del
  debounce es una sola ronda de 12; cinco rondas "frenéticas" seguidas dieron
  60 respuestas 200 y ningún panel en error.
- **C5 · regresión.** El mismo test de la reproducción, parametrizado con y sin
  filtro de empresa: 240 de 240 respuestas 200 en ~4 s (antes, 12 y 228
  excepciones en 81 s).
- **C6 · health checks.** `GET /healthz` (200 sin tocar la base, `async` para
  no usar el threadpool) y `GET /readyz` (`SELECT 1` con techo de 2 s, 503 si
  no responde). El Health Check Path de Render tiene que ser `/healthz`, **no**
  `/readyz`: si Render usara el que consulta la base, una base lenta reiniciaría
  el web service, que no arregla nada y corta a los que sí se estaban atendiendo.
  Hasta hoy no había ninguno configurado.
- **C7 · carga.** `carga/k6/test3_panel.js`: 30 cambios del filtro de empresa en
  60 s con los 12 pedidos abandonados a los 250 ms (el peor caso: sin ayuda del
  front nuevo), más 20 lectores; dos fases de 60 s (base y tormenta). Criterios:
  0 respuestas 500, lectores sin fallas y p95 de la tormenta ≤ 2 × el de la base.
  `correr.sh` lo corre si está `ADMIN_CLAVE`. **No se corrió contra Pruebas**.
- **C8 · runbook.** Sección 9 de `docs/OPERATIVA.md`: evidencia primero,
  `/healthz` vs `/readyz`, la consulta de `pg_stat_activity`,
  `pg_terminate_backend` de lo que sobra y el reinicio de Postgres como último
  recurso.

### Verificación en Pruebas (mismo día, ya desplegado el PR #6)

- **Health Check Path `/healthz`** cargado en `mitrabajo-pruebas` por la API de
  Render y verificado leyéndolo de vuelta. En `mitrabajo-demo` sigue vacío a
  propósito: demo todavía no tiene `/healthz`, y cargarlo antes de promover
  haría fallar sus deploys. Se carga después de `promover_demo.py`.
- **`test3_panel.js` contra Pruebas: APROBADO.** 20 lectores + el admin de UOM
  (13 empresas, 5.000 recibos) con 30 cambios de filtro en 60 s, 360 pedidos del
  panel abandonados a los 250 ms: 0 respuestas 500, lectores sin fallas, p95 de
  los lectores 2379 ms en la base contra 2264 ms en la tormenta (razón 0,95). Los
  ~2,3 s de p95 son latencia de red + servidor chico, no de la tormenta: son
  iguales en las dos fases. Salida en `carga/log/2026-09-19_test3_panel_aprobado/`.
  Límite honesto de la medición: no se contó cuántos de los 360 pedidos alcanzaron
  a contestar antes de abandonarse (los abandonados quedan con status 0), así que
  el cupo del panel casi no llegó a dar 503 y no se lo vio actuar contra el
  servidor real; eso sí lo prueba `test_dashboard_cupo.py`.
- **La primera corrida dio un APROBADO falso** y el error fue del script, no de la
  app: el admin no entró (clave distinta en Pruebas), la tormenta nunca corrió (0
  pedidos del panel) y los lectores solos aprobaron. Ahora `setup()` valida al
  admin antes de arrancar (con clave mala corta en 1,4 s con el motivo) y el
  veredicto exige que la tormenta se haya ejecutado (≥ 90 % de los 360 pedidos).

### Lo que quedó sin resolver

- **Cargar `/healthz` en `mitrabajo-demo` después de promover** (ver arriba).
- Decidir si la base de Pruebas (0,1 vCPU) sube de plan: decisión de AKG; el
  resultado de arriba es un insumo.
- **Hipótesis sin confirmar**: por qué reiniciar el web service no alcanzó
  (consultas huérfanas corriendo en una base de 0,1 vCPU). Los logs y las
  métricas del 18-sep no se guardaron; la Fase 2.5 del documento sigue siendo
  una hipótesis.
- **Scripts de carga masiva** (`cargar_lote_*`, `--limpiar`) que necesiten
  consultas de más de 15 s tienen que correr con `DB_STATEMENT_TIMEOUT_MS=0`
  (queda dicho en `DESPLIEGUE_RENDER.md`).
- Fuera de alcance, como pedía el plan: caché de agregados, endpoints `async`,
  observabilidad (Sentry, métricas de Render).
- Hallazgo aparte, de la bitácora y no de este bloque: `test_fechas.py` falla
  por `generar_bitacora.py` línea 62 (llama a `datetime.now()`).

## La Sala de mando: el esquema físico de la plataforma, vivo (2026-09-21)

Rama `feature/esquema-fisico`. Nació como un boceto a mano en un cuaderno:
Sd dibujó todos los componentes de la solución (PC de desarrollo con Docker,
Claude Code, GitHub, la API de Render, los dos entornos con su web y su
Postgres, la API de Claude en el medio, las cinco puertas de la app,
Cloudflare delante, Grafana y Sentry avisando por mail) y pidió primero que
Code lo descifrara, después que lo mejorara, y al final que fuera **una sola
pantalla viva** para aprender, mostrar y manejar pendientes, renovaciones y
costos.

### Cómo se llegó al diseño

1. **v1, cajitas y flechas** (`docs/esquema-fisico.html`, después
   reemplazado): la lectura del boceto con una tabla "en el papel → en el
   esquema" y las preguntas abiertas. Aclaraciones de Sd: "ADM" es
   `/entornos`, y "porta" bajo la API de Render es la **portación** de
   Pruebas a Demo (`promover_demo.py`).
2. **v2**: siete zonas tintadas, ícono `$` en lo que se paga, primer clic
   amplía la caja, y tres **recorridos con luz de neón** (un recibo de punta a
   punta, un error o anomalía, el camino de un cambio) pensados para que un
   inversor o un comercial entiendan la complejidad sin que sea "científico".
3. **Tres propuestas de dirección visual** (`disenos/esquema-propuestas.html`,
   fuera de git como todos los mockups): A "Sala de mando" (centro de
   operaciones nocturno con barrido de radar), B "Plano de circuito" (chips,
   pistas de cobre, serigrafía) y C "La colmena" (celdas hexagonales, fondo
   claro). Sd eligió A.
4. **v3 sobre A**: franja de color por zona en el lateral de cada caja, las
   cajas reubicadas para que **las flechas sigan el flujo físico** (entrega
   arriba de izquierda a derecha, personas a la izquierda, externos en el
   medio porque los dos entornos los llaman, vigilancia abajo saliendo de
   Pruebas y el aviso volviendo al equipo por el borde), **pelotitas
   circulando** por las líneas punteadas y las de tráfico, KPIs más chicos
   para darle espacio al radar, y **el halo del radar atado al estado
   general** (verde / amarillo / rojo / violeta = sistema caído). Después:
   KPIs de negocio, sin siglas personales, Cloudflare mostrando lo que va a
   hacer (dominio a registrar, DNS, certificado TLS, WAF), GitHub, Grafana y
   Cloudflare marcados como **pagos futuros** (`$` en contorno), zoom al 40%
   y un foco de luz que sigue al puntero, tomado del login de plataforma
   pero más chico y más sutil.

### La versión viva

Decisión de Sd: las cifras salen de Pruebas y "cuando se porte se porta
todo". Por eso el HTML dejó de ser un archivo en `docs/` y pasó a ser una
**página de la app**:

- `esquema.py`: los indicadores en SQL agrupado (recibos totales y de hoy,
  lecturas de IA de hoy con su costo a precio congelado, ingresos por rol en
  los últimos 15 minutos como aproximación honesta a "usuarios en línea",
  trámites abiertos y los que esperan al gremio, sindicatos activos, padrón y
  registrados). Recibe la sesión, no la abre.
- `GET /entornos/esquema` (`templates/esquema.html`) dibuja con los datos ya
  inyectados, y `GET /api/entornos/esquema` los refresca cada minuto sumando
  el **semáforo de Grafana** (`estado_alertas`): verde, amarillo, rojo, o
  gris cuando no hay vigilancia configurada; si el pedido falla, la página
  pasa sola a violeta, que es exactamente "la app no responde". El estado de
  **cada entorno** sale de su propio `/api/version` (público, con CORS,
  como lo hace la landing): responde = en línea con su versión. Hasta que
  Demo tenga esa ruta promovida dice "sin respuesta", y es verdad.
- El vencimiento más próximo sale de `observabilidad/config.json`
  (`panel.renovaciones()`), la seguridad del tablero del XSK
  (`por_resolucion` + cuántos bloquean). Lo único que sigue "a completar" es
  el **gasto mensual**: los planes de Render y el costo de Claude no están
  en ningún archivo todavía.
- Mismo gate que toda la landing (`_exigir_pase`), 404 en la demo.
- Catalogada en Recursos como el primer recurso **de tipo enlace del
  repositorio** (`recursos.SEMILLA` con `url` en vez de `archivo`;
  `del_repositorio` y `del_repositorio_por_clave` lo contemplan).
- Tests: `test_esquema.py` (5). Plataforma 0.34.01.

Pendientes anotados en la propia página: gasto mensual, decidir Telegram
como canal y Cloudflare como perímetro (ver Pendientes de CLAUDE.md).

### Los logos de cada producto (mismo día)

Pedido de Sd: "un mini ícono de cada producto o servicio que usamos, para
mejor identificación". Los íconos de línea dibujados a mano se reemplazaron
por los **logos oficiales** en su color de marca, sobre un círculo claro
(así GitHub, Anthropic, Render y Sentry, que son casi negros, también se
ven). Salen de Simple Icons 16.32.0 (CC0) y van **vendoreados** en
`static/marcas.svg`, un símbolo por marca, con sello `?v=`; jamás CDN. ARCA
no está en ningún catálogo: Sd pasó el isotipo y va como PNG chico
(`static/marcas/arca.png`, 96 px) recortado en círculo. Georef no tiene
marca: lleva un mapita dibujado. Usuarios y equipo, un ícono genérico de
persona. Un test verifica que cada marca declarada en la plantilla tenga su
símbolo en el sprite y que los dos archivos se sirvan. Plataforma 0.34.02.

**Recuperación de la rama.** Los cinco commits de la v3 y de la versión viva
se habían hecho, sin advertirlo, sobre la rama `docs/xsanders-herramienta`
(la copia de trabajo cambió de rama en el medio), así que el PR #42 mergeó
solo la v1 y la v2. Se aplicaron con cherry-pick sobre `main` en la rama
`feature/esquema-logos`, con la bitácora resuelta a mano (la línea de
`main` más la de la Sala de mando).

### Reorganización de `/entornos`: la Sala de mando como pestaña (mismo día)

Pedido de Sd, apenas mergeada la Sala de mando: la pestaña **Actividad se
va** (ya no tenía sentido: sus números están en la Sala, mejor contados) y
**Observabilidad pasa a tener dos pastillas**: "Sala de mando" (este
desarrollo, por defecto) y "Observación técnica" (la solapa de Grafana,
Sentry y avisos tal cual estaba). La Sala va **incrustada en un iframe** a
`/entornos/esquema?embebida=1`: la página sigue existiendo suelta (y
enlazada desde Recursos), con su propio CSS y JS aislados del de la
landing, y en modo embebido solo esconde el enlace "← Entornos". El iframe
**se carga recién cuando se muestra**: abrir la landing no dibuja el esquema
ni pide sus datos si nadie lo va a mirar. La pestaña Observabilidad dejó de
estar deshabilitada fuera de Pruebas, porque la Sala de mando existe en
cualquier entorno con landing; la pastilla técnica sigue diciendo que se
administra desde Pruebas. Se fueron `templates/_actividad.html`, su CSS y
su JS, la ruta `GET /api/entornos/actividad` y la variable
`actividad_local`; `db.actividad_resumen` y `db.registrar_acceso` quedan
(AccesoLog alimenta "usuarios en línea"). Tests: `test_actividad.py`
ajustado (la pestaña y la API ya no existen), `test_esquema.py` (7).
Plataforma 0.35.01.

### El CI en cuatro partes paralelas (mismo día)

Sd preguntó por qué el CI tardaba tanto: 10 minutos por corrida. Medido en
el log: un minuto de preparación, cinco de pytest y **cuatro de arranque de
proceso**, porque los 111 archivos corren uno por uno en su propio proceso
(regla del proyecto, que no se toca). La suite se reparte ahora en **cuatro
trabajos de GitHub Actions que corren a la vez**, cada uno con su Postgres
y con cada archivo todavía en su propio proceso. `ci_reparto.py` decide qué
archivo va a cuál (orden alfabético, módulo cuatro, determinista) y
`test_ci_reparto.py` verifica que las partes no se pisen, cubran todos los
archivos y que la matriz del workflow declare exactamente `PARTES`
trabajos: agregar una quinta parte sin tocar la lista falla en el propio
CI. `fail-fast: false` para que una parte rota no cancele las otras, y la
caché de pip para ahorrarse la descarga de dependencias. Sin código de app.

### El iframe decía "refused to connect" (mismo día)

Sd entró a la pestaña nueva y vio un rectángulo blanco; el enlace de abajo
sí abría. Causa: las cabeceras de seguridad de H-0007 prohíben enmarcar
cualquier página de la app (`X-Frame-Options: DENY` y
`frame-ancestors 'none'`), y el iframe de la landing es exactamente eso.
La ruta `/entornos/esquema` ahora, **solo con `?embebida=1`**, responde
`SAMEORIGIN` y `frame-ancestors 'self'`: se puede enmarcar desde la propia
app y desde ningún otro sitio; suelta, sigue con `DENY`. El middleware usa
`setdefault`, así que lo que pone la ruta manda. Test en `test_esquema.py`
(8). Plataforma 0.35.02. Lección: cuando el CI no verifica una pantalla en
el navegador real, un iframe hay que probarlo servido, no desde un archivo
local (ahí el marco no carga por otro motivo y el error se confunde).

### La Sala de mando a pantalla completa (mismo día)

Sd la vio dentro de la pestaña, recortada entre el título de la landing y
Recursos, y pidió lo contrario: **toda la pantalla, sin títulos ni
Recursos, solo un botón para volver y el logo de Colm3na**. La Sala es
ahora una **capa fija** sobre la landing (`.sala-full`, el iframe ocupa el
viewport entero) con una cápsula flotante arriba a la derecha: el logo de
plataforma y "← Volver a Entornos"; Esc también cierra. Se abre sola al
entrar a Observabilidad (la pastilla por defecto) o al elegir la pastilla,
y al volver queda en la pestaña una tarjeta con "Abrir la Sala de mando"
para reabrirla sin salir. El iframe sigue cargándose recién la primera vez
que se abre. Plataforma 0.35.03.

### Indicadores compactos con burbuja (mismo día)

Los indicadores de arriba crecían con el texto: la lista de sindicatos o el
desglose de ingresos ocupaban tres o cuatro líneas y le robaban espacio al
radar. Ahora cada tarjeta tiene **dos líneas fijas** (etiqueta y cifra en
la primera, un resumen corto en la segunda, cortado con puntos suspensivos)
y **el detalle completo sale en una burbuja al pasar el mouse**: la lista
entera de sindicatos, el desglose por rol de los ingresos con la
explicación de los 15 minutos, cómo renovar el token que vence, los
hallazgos del XSK por estado, qué se paga y qué se pagará. Una sola burbuja
para toda la página, que sigue al puntero y se acomoda para no salirse de la
pantalla. Plataforma 0.35.04.

### Cabecera de una línea y botón circular de volver (mismo día)

Pedido de Sd: la cabecera ocupaba dos renglones con una bajada larga y las
tarjetas desperdiciaban ancho. Ahora la cabecera es **una sola línea**: el
logo de Colm3na y el título a la izquierda, el semáforo de estado general a
la derecha, sin bajada. Las tarjetas se reparten en las columnas que entren
(`auto-fit`, mínimo 168 px) con menos aire lateral, así en una pantalla
ancha van las diez en una fila. Y el volver es un **botón circular flotante
abajo a la derecha**, siempre visible: embebida en la landing le pide al
padre por `postMessage` (mismo origen) que cierre la capa; suelta, va a
`/entornos`. La cápsula que la landing dibujaba arriba a la derecha se fue,
porque la Sala trae su logo y su botón. Plataforma 0.35.05.

### La ficha flota sobre el radar (mismo día)

Sd: el panel de la derecha le quitaba un cuarto del ancho al radar y el
esquema seguía sin verse entero. La ficha ya no es una columna: es un
**panel flotante** que aparece al pasar el mouse por una caja, **del lado
contrario a la caja** para no taparla (a la derecha si la caja está en la
mitad izquierda y viceversa), alineado a su altura, y desaparece al salir.
Con un clic se **fija** (borde ámbar, se pueden usar sus botones) hasta
otro clic en la caja o en el fondo. Mientras corre un recorrido, la
narración va en el mismo panel, fijado a la derecha. Los tres botones de
recorrido pasaron a la cabecera, entre el título y el semáforo, y el
título dice solo "Sala de mando": el logo al lado ya dice Colm3na. El radar
ocupa ahora todo el ancho. Plataforma 0.35.06.

### La Sala entra en la ventana, y "solo radar" a pantalla completa (mismo día)

Sd reportó tres cosas: el botón de volver "desapareció", las tarjetas
flotantes salían cortadas a los costados, y quería un modo de pantalla
completa real (sin barra del navegador ni del sistema, solo el radar) que
se cierre con el mismo botón de volver. Reproducido con la app servida en
local y la Sala dentro del iframe: **la página medía 1.146 px en una
ventana de 900**, así que el tercio inferior del radar quedaba afuera, una
caja ampliada del borde inferior (Telegram) se dibujaba por debajo del
viewport y el botón flotante caía sobre esa zona cortada. La raíz era el
alto: `.marco` es ahora una columna de `100vh` sin scroll (cabecera y
tarjetas miden lo suyo, el radar se queda con el resto y el SVG se escala
para caber entero), así nada queda fuera de la ventana a ningún tamaño.

**Pantalla completa "solo radar"**: un segundo botón redondo (cian, encima
del de volver) pide el fullscreen del navegador. Embebida en la landing lo
pide el padre sobre su capa por `postMessage` (la activación del clic en
el iframe alcanza a los ancestros del mismo origen; el iframe lleva
`allow="fullscreen"` igual) y avisa al iframe cuando entra y sale; suelta,
lo pide la propia página. En ese modo `body.solo-radar` esconde cabecera,
tarjetas y leyenda: queda el radar a toda la pantalla. **El botón de volver
sale de la pantalla completa** si está en ella, y si no, como antes,
cierra la capa o vuelve a `/entornos`. Plataforma 0.35.07.

### Los tres ▶ como botones circulares dentro del radar (mismo día)

Sd: que los tres recorridos sean botones circulares de play, cada uno de su
color, con un rótulo corto (Recibo, Error, Código), y que sigan a mano en
la pantalla completa. Salieron de la cabecera (que en modo "solo radar" se
esconde) y viven ahora **adentro del radar**, abajo a la izquierda:
ámbar, rojo y cian, con el rótulo debajo en condensada; el que está
corriendo queda encendido con un halo de su color hasta que termina o se
detiene. Plataforma 0.35.08.

### Los indicadores se mudan a Observación técnica; la Sala es solo el radar (mismo día)

Última vuelta de Sd tras mirar todo con calma: los indicadores de negocio
pasan a la pastilla **Observación técnica** (sin repetir lo que esa solapa
ya tenía: el semáforo, el uptime y los vencimientos de tokens quedan donde
estaban; se suman recibos leídos, usuarios en línea, trámites abiertos,
sindicatos activos, afiliados registrados y gasto del mes, leídos de
`/api/entornos/esquema` con las tarjetas de siempre de la landing). Con eso
la Sala embebida es **solo el radar**, sin cabecera ni tarjetas, y
**elegirla abre directamente en pantalla completa** del navegador (el clic
en la pastilla es la activación que el navegador exige; al entrar por el
hash de la URL no hay clic y queda la capa sola). **Volver deja abierta la
pastilla Observación técnica**, no el menú principal: sale del fullscreen,
cierra la capa y cambia la pastilla. Suelta (desde Recursos) la Sala
conserva la cabecera y el botón de pantalla completa. Plataforma 0.35.09.

## El video "Panel de Control": la Sala de mando en 20 segundos (2026-09-21/22)

Pedido de Sd: un video dinámico de 15–20 s de la Sala de mando con el tango
electrónico del proyecto. Los play de Recibo y de Código encienden los
circuitos, los clics amplían cajas, un tramo va en vuelo 3D siguiendo el
circuito, hay partes a velocidad normal, aceleradas y en cámara lenta, y los
cambios de imagen caen al ritmo de la música. Arranca con el logo sobre azul
y "Panel de Control / Arquitectura de Desarrollo y Operación", y cierra con
el logo. Está en Recursos (`video-panel-de-control`); las fuentes para
regenerarlo, en `disenos/video-panel-control/` (fuera de git, con su `LEEME.md`).

**La música no sale del video anterior.** `mi-trabajo-recibos-tramites.mp4`
tiene locución encima ("eso no va", Sd), así que Sd pasó el tema limpio
(1:58, 117,5 BPM). Se usa el tramo 90,836 → 110,836 s: arranca en inicio de
frase, trae los cortes secos de 93–97 s y termina con el remate del tema, así
el video termina cuando termina el tango, sin fundido inventado. Sin voz que
cuidar va a volumen pleno: −10,8 LUFS con el pico a −1,1 dB. Se probó
dejarlo en −9,2 LUFS y la compresión AAC lo pasaba de 0 dB (+0,3 dBTP): lo que
HyperFrames bajó al mezclar era justo el margen para no saturar.

**Por qué se filma cuadro por cuadro y no se graba la pantalla.** La Sala
anima con `setTimeout` (los pasos de los recorridos), CSS (el barrido, el
neón) y SMIL (las pelotitas, los LEDs). Nada de eso se puede ubicar en un
instante dado, que es lo que necesita un editor de video, y grabar la
pantalla en vivo da cuadros irregulares y texto borroso. `captura/vt.js` se
inyecta antes que la página y reemplaza el reloj: temporizadores, `Date` y
`performance.now` avanzan solo cuando el filmador lo pide, las animaciones CSS
se pausan y se ubican a mano en cada cuadro, y las SMIL con `setCurrentTime`.
Con eso la cámara lenta y el acelerado son reales (cada cuadro es la página
dibujada en ese instante), y los pasos de cada recorrido se reparten
(`pasos[k].ms`) para que el neón salte exactamente en el golpe de la música.
La cámara (zoom 2D y vuelo 3D con `perspective` sobre el `<svg>`) deja quietos
los botones, la ficha y el cursor, que se dibuja aparte. Cada cuadro se toma a
3840×2160 y se reduce a 1080p, y el desenfoque de movimiento promedia 4 a 6
subcuadros (con 3 se veían copias fantasma). La página se renderiza suelta
desde `templates/esquema.html` de `main`, sin servidor ni login: es el mismo
código que corre en Pruebas.

**El vuelo 3D.** La línea de Desarrollo está en el borde superior del dibujo:
con la cámara mirando hacia adelante sobre ella, medio cuadro quedaba en negro
(más allá del borde no hay nada). Se subió la línea al tercio superior del
cuadro, se bajó la inclinación a 50°, se ocultó el barrido del radar durante
el vuelo (quieto sobre el plano inclinado parecía un triángulo) y se dibujó una
grilla de piso que acompaña al plano hasta el horizonte.

## Una persona, un domicilio (2026-09-22)

Lo reportó Sd así: "he detectado una inconsistencia en la informacion de
personal del trabajador, que puede tener un origen mas complejo que un error
de codigo". Tres síntomas: el alta que hace el sindicato no pide lo mismo que
el afiliado completa después en su perfil; la carga de foto de perfil falla; y
el CUIL 20202790411 parecía tener una dirección en su perfil y otra en la
información del sindicato, "pareciera que hay algo guardado en dos lugares".

Tenía razón en el diagnóstico de fondo, y las tres cosas resultaron ser
problemas distintos.

### La foto: la CSP no dejaba pasar los blob

No era de AEFIP ni de ningún sindicato: estaba roto para todos desde el
2026-09-20, el día que XSK estrenó las cabeceras de seguridad (H-0007).
`main.CSP` declaraba `img-src 'self' data: https:`, sin `blob:`.

Para no subir una foto de 4 MB al servidor, `redimensionarFotoPerfil()`
(portada.html) la achica en un `<canvas>`, y para eso primero tiene que
cargarla en un `<img src="blob:...">` fabricado con
`URL.createObjectURL(archivo)`. Sin `blob:` en `img-src`, el navegador bloquea
esa carga, salta `img.onerror` y la promesa se rechaza con "No se pudo leer la
imagen".

Lo que hace que el bug sea difícil de encontrar desde el servidor: **el
archivo nunca sale de la máquina de la persona**. No hay request, no hay error
4xx, no hay nada en los logs de Render ni en Sentry. Solo un cartel en la
pantalla. Y la foto que Sd ya tenía cargada se seguía viendo, porque era
anterior a la CSP: el síntoma era "no puedo cambiarla", no "no tengo".

Se confirmó levantando un servidor mínimo con esa misma cabecera y un `<img>`
apuntado a un blob: BLOB_BLOQUEADO con la CSP de entonces, BLOB_OK agregando
`blob:`. El mismo defecto afectaba a la foto del empleador
(`empresa_portada.html`) y a las miniaturas y videos de Recursos
(`entornos.html`), que además necesitan `media-src`.

Fix: `img-src 'self' data: blob: https:` y `media-src 'self' data: blob:`. Un
`blob:` no es una fuente externa -- lo fabrica el propio documento a partir de
un archivo que la persona eligió --, así que no abre ninguna puerta que
`data:` no tuviera ya abierta. Regresión en `test_xsk_correcciones.py`, que
hasta ese día no probaba el CONTENIDO de la CSP, solo su presencia.

### Las dos direcciones eran dos entornos

En Pruebas, el CUIL 20202790411 tiene un solo empadronamiento y un solo
domicilio ("pueyrredon 1362, barrio norte"). En Demo, el mismo CUIL tiene "La
rioja 893" con altura "892" y ciudad "Caba" -- la basura típica del formulario
de texto libre de antes. Demo corre la rama `demo`, que quedó en el esquema
viejo (columnas `piso`/`ciudad`, sin CP ni coordenadas): son dos bases
distintas con dos versiones distintas de la app, no dos lugares dentro de una.

### Pero abajo había un problema real, y era el que Sd intuía

`Trabajador` es una fila POR SINDICATO. Nombre, domicilio, teléfono y mail
vivían ahí, así que una persona empadronada en dos gremios tenía **dos
copias** de sus datos personales. Y las cuatro puertas por las que entran esos
datos no escribían igual:

- `/trabajador/registro` copiaba el domicilio a **todos** los
  empadronamientos del CUIL, con el comentario "es una sola persona y vive en
  un solo lugar".
- `/api/perfil` escribía **solo en el sindicato activo**, con el comentario
  "no hay un domicilio único de la persona en este modelo".

Dos rutas del mismo archivo, con dos modelos mentales opuestos y un comentario
cada una explicando el suyo. La misma persona editando en dos pantallas dejaba
dos resultados distintos, y nada indicaba cuál era el bueno. La divergencia ya
existía: un CUIL en Pruebas, uno en Demo y uno en la base local, los tres con
dos nombres y dos direcciones.

Había además una **tercera copia**: `CuentaTrabajador.nombre`, que existía, la
llenaba solo el cargador de datos sintéticos y **no la leía nadie** en toda la
app. La cuenta de Sd la tenía vacía mientras el padrón decía "Sandro Navello".

### La decisión: la persona es la dueña

Sd eligió, entre tres opciones, que el dato sea de la persona y exista una
sola vez. Nombre, domicilio, teléfono y mail se mudaron a `CuentaTrabajador`;
`Trabajador` quedó con lo que de verdad cambia de un gremio a otro: seccional,
credencial, CUIT del empleador, activo, registrado.

**La pieza que hace que "un solo lugar" sea cierto**: la fila de la persona
existe desde que el CUIL entra al PADRÓN, no desde que se registra. Si no, el
alta del admin necesitaría un segundo lugar donde escribir los datos de quien
todavía no tiene cuenta, y volveríamos al problema. Por eso `clave_hash` puede
estar vacío: vacío significa "todavía no eligió clave", no "no existe", y
`auth.verificar_clave` ya devolvía False con un hash vacío, así que ninguna de
esas filas sirve para entrar. Quién se registró lo sigue diciendo
`Trabajador.registrado`, que es por sindicato y alimenta el KPI del panel.

Toda escritura pasa por `db.guardar_datos_personales` (que ignora lo que llega
en `None`, así una pantalla que edita el domicilio no borra el teléfono que
cargó otra) y `db.asegurar_cuenta`. Toda lectura del padrón, por
`db.padron_del_sindicato(s, sid)` -- que recibe la sesión abierta, como manda
la regla de una sola conexión por request -- o por un JOIN explícito por CUIL
en las consultas del Panel Sindical, las encuestas y el ruteo de
notificaciones por provincia.

**Consecuencia buscada, y dicha en pantalla**: lo que corrige el admin de un
gremio lo ven el afiliado y los otros gremios. La pestaña Trabajadores lo
explica en dos renglones, arriba de la tabla, en vez de dejar que se descubra.

**La migración (a7e3f90b5c21) consolida lo que ya diverge** con una regla para
el domicilio y otra para el resto. El domicilio se copia **entero** desde un
solo empadronamiento -- son seis campos que valen como un dato, y fusionarlos
daría una dirección que no existe en ninguna parte, la calle de una ciudad con
la localidad de otra --, eligiendo la fila más completa: primero la que tiene
coordenadas, después la que tiene más campos cargados y, empatando, la del
sindicato más viejo. El nombre, el teléfono y el mail se resuelven **uno por
uno**, con el primer valor no vacío por orden de sindicato: no son parte del
bloque, y atarlos a él haría perder el teléfono que cargó un gremio solo
porque la dirección buena la tenía el otro. Se probó recreando a mano la
divergencia en la base local (un gremio con el teléfono y nada más, el otro
con nombre y domicilio completo con coordenadas) y el resultado tomó de cada
uno lo que correspondía.

`downgrade` devuelve las columnas y copia lo consolidado a todos los
empadronamientos: el esquema vuelve, la divergencia anterior no. Es el punto
del cambio.

**El costo del cambio fueron los tests**: 45 fixtures en 40 archivos creaban
`Trabajador(nombre=..., provincia=...)`. Se reescribieron con un script que
usa `ast` para ubicar cada llamada y sus keywords por posición y hace cirugía
sobre el texto, para no perder formato ni comentarios. Tuvo un bug que vale
anotar: **`ast` cuenta las columnas en bytes UTF-8 y Python corta strings por
caracteres**, así que sobre una línea con una tilde (`provincia="Córdoba"`) el
corte se iba uno de más y se comía un paréntesis.

### Y el registro pasó a pedir lo mismo que el perfil

Era el otro pedido de Sd. El registro pedía CUIL, clave y domicilio; el perfil
pedía además nombre, teléfono y mail. Quien se registraba abría "Tu perfil" un
minuto después y se encontraba con un formulario que no había visto nunca.
Ahora pide los mismos campos, en el mismo orden y con la misma marca de
obligatorio y opcional (teléfono y mail estaban sin marcar en el perfil y en
el alta del admin: se marcaron en los tres).

Dos diferencias que quedan a propósito: el registro pide además CUIL y clave
(es un alta), y el perfil recibe además el globo del mapa, que no está en el
registro porque ubicar un punto es una tarea de escritorio y el alta es el
momento de menos paciencia de toda la app.

Y una regla que tuvo que quedar escrita: **en el registro, un campo vacío no
borra lo que el padrón ya tenía**. El formulario no puede mostrar lo que el
sindicato sabe de un CUIL (lo averiguaría cualquiera tipeando CUILes ajenos),
así que dejar el teléfono en blanco significa "no lo completé". En el perfil
es al revés: ahí se ve lo cargado y borrarlo es una decisión.

`test_datos_personales.py` verifica que las dos pantallas pidan lo mismo
comparando la FIRMA de las dos rutas y no el HTML: es el contrato de verdad, y
un campo que el formulario muestre pero el servidor no reciba se pierde igual
sin avisar.

### Lo que quedó afuera

**El empleador tiene exactamente el mismo problema y no se tocó.** `Empleador`
es una fila por sindicato con `razon_social`, `domicilio`, `telefono`,
`provincia` y `mail`, y `/api/empresa/perfil` escribe solo en el sindicato
activo -- igual que el perfil del trabajador antes de este cambio. Peor
todavía: su `domicilio` sigue siendo un texto libre, nunca se migró al bloque
estructurado de `geo.CAMPOS_DOMICILIO`. Quedó anotado en BACKLOG.md; hacerlo
en el mismo bloque duplicaba el tamaño del cambio y el pedido era sobre el
trabajador.


## La portada del afiliado, esquema "Tablero" (2026-09-23)

El pedido de Sd fue "en escritorio las tarjetas son demasiado largas y queda
mucho espacio, y las letras de los títulos son chicas y difíciles de leer".
La causa no era de gusto y estaba en una línea: **`.pad` no tenía ancho
máximo**. En un monitor de 1920 la grilla de `.tarjetas` (3 columnas arriba
de 700 px) repartía todo el ancho disponible, así que cada tarjeta terminaba
midiendo unos 600 px, con un `min-height: 88px`, el ícono arriba, el texto
abajo y un título de 13 px en el medio de todo ese aire. No era "poca
letra": era una tarjeta que se estiraba sin tope.

**Tres mockups antes de tocar código**, en `disenos/portadas-propuestas.html`
(la carpeta está en `.gitignore`): A "Respiro" (la de hoy, con tope de ancho
y tipografía más grande), B "Tablero" (dos columnas: acción a la izquierda,
novedades a la derecha) y C "Mesa de trabajo" (agrupada por familias, pensada
por el panel del sindicato con sus 15 accesos). Cada propuesta se renderiza
dentro de un `<iframe>` de 1440 y otro de 390 al mismo tiempo, así las media
queries responden al ancho del iframe y no al de la página: lo que se ve en
el panel "Escritorio" es literalmente el CSS a 1440. Sd eligió la B.

### Qué cambió

- **Tope de 1320 px centrado** y dos columnas arriba de 1040 px
  (`minmax(0,1fr) 352px`). Abajo de eso se apila y queda como antes.
- **Los accesos son horizontales**: ícono en una pastilla a la izquierda,
  título y estado a la derecha, flecha al final. Es la forma que llena el
  ancho en vez de dejar hueco, y el título sube de 13 a 19 px.
- **La tarjeta principal dice números reales.** `db.resumen_recibos_trabajador`
  devuelve cuántos recibos verificó en lo que va del año y cómo salió el
  último; la tarjeta muestra "72 · recibos verificados este año" y "Julio
  2026 · con diferencias para revisar". Antes decía "Revisá tus aportes", que
  no le informaba al afiliado nada que él no supiera ya. Sin ningún recibo
  todavía no inventa un cero: cambia el texto e invita a subir el primero.
- **Novedades y Beneficios suben al riel**, donde se ven al entrar, en vez de
  quedar al final de un scroll largo.

### Las dos cosas que Sd pidió conservar

**La foto de la noticia.** En la primera versión de la propuesta B el riel las
había reducido a un hilo de texto. La miniatura ya existía (44 px,
`/noticia-imagen/{id}/1`): ahora sube a 62 px y la más nueva lleva filo de
acento, el mismo recurso que ya usa `.notif-item.no-leida`. La noticia sin
imagen sigue cayendo en el ícono genérico, del mismo tamaño, para que los
títulos queden alineados.

**El carrusel de beneficios**, rehecho como pieza de marketing: imagen a
sangre con velo oscuro de abajo hacia arriba, el rubro como chip en acento,
la descripción en condensada cortada a dos renglones (la escribe el sindicato
y puede ser larga; si no, la tarjeta cambia de alto entre una lámina y la
siguiente) y la vigencia al pie. La fluidez son cinco cosas concretas:
deslizamiento con curva de salida de 620 ms, **zoom lento sobre la lámina
activa** (Ken Burns de 7 s, que es lo que hace que una tarjeta quieta parezca
viva), barra que muestra cuánto falta para la que sigue, arrastre con el dedo
que sigue la mano y decide al soltar, y **pausa al pasar el mouse** -- nadie
quiere que se le mueva lo que está leyendo. Las cinco se apagan con
`prefers-reduced-motion`.

Dos decisiones del carrusel que conviene recordar:

- **Clases propias (`.car-*`) y no las `.carrusel*` de marca.css.** Esas las
  sigue usando la vista previa del panel de admin y no tienen por qué cambiar
  juntas.
- **La imagen pasó de `contain` sobre una tira de 88 px a `cover` sobre
  16/11.** Las imágenes cargadas hasta ahora se van a ver recortadas si son
  verticales: hay que pedirle al sindicato que las suba apaisadas.

### La profundidad, sin un solo color nuevo

Sd trajo como referencia una app de club de pádel hecha con Code. Lo que se
tomó de ahí son cuatro recursos, ninguno de los cuales agrega color: dos
**manchas de luz difuminadas** (que son el primario y el acento del PROPIO
sindicato, al 42% y 16% con blur de 110 px), una **retícula de colmena** muy
tenue de fondo -- el equivalente nuestro a sus líneas de cancha --, la
**trama diagonal más fina** (1 px cada 6) y **radios más grandes** en las
piezas principales. En la portada clara las manchas se apagan: dos blobs
sobre papel se ven como una mancha de impresión.

### Lo que se verificó

Contra el local con Postgres: **La Bancaria** (con logo y con 20 beneficios
sintéticos) en 1440 y en 375, la variante clara forzada por DOM, y el
carrusel medido en vivo -- avanzó solo a la quinta lámina, `carMover(1)`
pasó a la sexta, los puntos siguieron el estado y la barra corrió. Tests:
`test_portada` (12, cuatro nuevos: números reales, el caso sin recibos, la
foto de la noticia y el carrusel), `test_beneficios`, `test_encuestas`,
`test_modulos`, `test_noticias`, `test_notificaciones`, `test_modales`,
`test_fechas`, `test_datos_personales` y `test_codigos_error`.

Dos tests había que tocarlos y valía la pena entender por qué. El de
beneficios afirmaba las clases viejas del carrusel (prueba lo mismo de
siempre: con una sola lámina no hay a dónde ir, así que no se dibujan ni
flechas ni puntos). Y el de encuestas buscaba `class="acceso" href="/app?tab=
encuestas"`; al aflojarlo al href pelado empezó a dar falso negativo, porque
ese mismo href aparece **dentro de un template literal del JS** de
notificaciones. Quedó con la clase nueva.

### Lo que NO cambió

Las portadas del sindicato, la empresa y la plataforma siguen con el esquema
anterior (`.tarjetas` + `.acceso` de marca.css). El pedido era sobre la del
afiliado y llevarlas a las cuatro de una vez es otro bloque.


### El mismo esquema en las otras tres portadas (2026-09-23)

Sd pidió llevarlo a sindicato, plataforma y empresa, en ese orden. Lo que
obligó a pensar antes de copiar fue **dónde poner el CSS**: cuatro copias del
mismo bloque en cuatro `<style>` es exactamente lo que este proyecto ya vivió
con el encabezado. Las cuatro portadas cargan `marca.css`, así que ahí va.

**Y ahí apareció el problema de verdad**: `.fila`, `.filas`, `.pastilla`,
`.mini`, `.txt`, `.nov` y `.sec` **ya existen** en admin.html, dashboard.js,
encuesta_resultados.js, entornos.html y empresa.html. `marca.css` la carga
casi toda la app, así que subir esas clases sin prefijo habría pisado media
docena de pantallas sin que ningún test lo notara (son estilos, no
comportamiento). Por eso todo el bloque quedó prefijado **`pt-`**
(`.pt-fila`, `.pt-pastilla`, `.pt-hero`…), y el renombre se hizo solo sobre
selectores CSS y atributos `class="..."`, nunca sobre texto libre: "una fila
por sindicato" y "dos columnas" son frases que aparecen en los comentarios.

Cada portada quedó con lo suyo:

- **Sindicato**: hero para el Panel Sindical (sin cifra propia -- la portada
  no tiene de dónde sacarla sin pegarle a la base, y el Panel es justo la
  pantalla que las trae todas) y los 14 accesos restantes en **tres
  columnas** (`.pt-tres`, un modificador para las portadas sin riel: en dos
  columnas 15 accesos son una lista larguísima). Se fue la estrella de la
  esquina del módulo nuevo: en una tarjeta chica marcaba algo, sobre el hero
  es ruido. La etiqueta NUEVO queda.
- **Plataforma**: hero para Sindicatos, que es lo que se hace ahí el 90% de
  las veces, y los otros siete accesos en tres columnas.
- **Empresa**: sin hero. Son dos accesos y ninguno es "el principal"; un hero
  ahí sería una jerarquía inventada. De paso se estrenó el globo de novedades
  de Trámites, que **ya se contaba en el contexto y no se mostraba**: un
  expediente con respuesta del sindicato no se veía hasta entrar.

### El círculo de perfil del sindicato

Sd lo pidió "en el mismo lugar" que en la app del afiliado. Es de **lectura**:
abre una ficha con nombre, usuario, CUIL, rol, seccional, área y sindicato.
No edita nada -- cambiar la clave de un usuario del panel sigue siendo cosa
de plataforma, y los permisos los da el Super Admin desde Áreas y Usuarios.

La foto sale de `CuentaTrabajador`, o sea **del CUIL**, no de una copia
guardada en `UsuarioSindicato`: quien trabaja en el gremio y además está
afiliado tiene una sola foto, igual que tiene un solo domicilio. Quien no
está en el padrón -- que es un caso real y no un error, como Elena Vidal de
Prensa en la demo -- simplemente no tiene, y se ve el ícono.

Un detalle que costó encontrar: `.fila-hola` (el flex que pone el saludo y el
círculo en la misma línea) vivía en el `<style>` de portada.html y de
empresa_portada.html. Al llevar el esquema al sindicato, el círculo caía
debajo del saludo. Ahora está en `marca.css` con el resto.

## Avisos por Telegram: errores al instante y el resumen del día (2026-09-23)

Rama `feature/avisos-telegram`. Sd pidió "agregar mi número para que me
lleguen alertas como las de Sentry y un resumen de la actividad del día
tomado de los KPI que ya tenemos: algo simple y que no agregue costos".
Telegram es lo único que cumple las tres: API oficial gratuita, un POST sin
librerías, y un bot que se crea con BotFather. WhatsApp exige cuenta de
empresa aprobada y cobra por conversación; los SMS se pagan uno por uno.

**Lo que se construyó.** `telegram.py` (puro: `enviar`, `avisar_error` con
freno de 10 minutos por código, `texto_resumen`, sin claves en el repo) y
`resumen_diario.py` (hilo en la app, a la hora de `TELEGRAM_RESUMEN_HORA`,
21:00 por defecto porque lo pidió Sd). El handler global manda a Telegram
lo mismo que a Sentry, sin personas, en otro hilo. El resumen reclama el
día con `db.reclamar_aviso_diario` (tabla `avisoenviado`, migración
`b3c7e1d9a4f2`): un INSERT que solo gana un worker. Grafana suma un segundo
punto de contacto (`sdn-telegram`) y una política de dos rutas, solo si el
entorno trae las claves. La pestaña Observación técnica muestra el estado y
tiene dos botones: prueba y "resumen ahora". La Sala de mando dibuja
Telegram como activo cuando está configurado (cierra esa decisión
pendiente). Tests: `test_telegram.py` (11). Plataforma 0.36.01.

**El token pasó por el chat.** Sd pegó el primer token en la conversación
por error de portapapeles; se le pidió revocarlo en BotFather y cargar el
nuevo directo en Render, que es la regla: los secretos no pasan por Code.

### El servidor en el resumen: picos, horarios y congestión (mismo día)

Con el primer resumen ya en el teléfono, Sd pidió "una línea o dos de cómo
funcionó el servicio web, si se congestionó, si tuvo picos en algún horario,
y lo mismo para la base, con algún número si hiciera falta". Las métricas
ya existían: son las que el colector manda a Grafana cada cinco minutos.
`observabilidad/metricas_dia.py` las lee de Render para las últimas 24
horas (CPU y memoria contra el límite del plan, pedidos HTTP por código de
estado, latencia p95, conexiones de la base) y las resume en dos líneas con
las horas en Buenos Aires: pico de CPU y cuándo, promedio, pico de memoria,
cuántos pedidos, la hora más cargada, cuántos 5xx, la latencia máxima; y
para la base CPU, memoria y conexiones máximas. El veredicto "sin
congestión / hubo congestión: …" usa el mismo criterio que las alertas del
tablero pero mirando el día entero (CPU al 80 %, cinco 5xx, p95 de 3 s).
Lectura y análisis separados: el análisis es puro y se prueba con series
inventadas. Sin `RENDER_API_KEY` o con Render caído, el resumen sale igual
con una línea que lo dice. Plataforma 0.36.02.

## Reportes unificados y la cláusula de confidencialidad (2026-09-24)

Pedido de SDN: las dos listas de recibos del panel del sindicato --Reportes
y Cotizantes-- pasan a ser una sola, "Reportes", y se le suman los recibos
que el afiliado verificó y NO envió, sin datos que lo identifiquen a él ni a
su empresa, y solo si el sindicato aceptó por contrato una cláusula de
confidencialidad.

### De dónde salían las dos listas

- **Reportes** leía la tabla `Reporte`: los recibos que el afiliado
  "reportó" por tener diferencias, con un estado (nuevo / en revisión /
  resuelto) que nadie gestionaba.
- **Cotizantes** leía `EnvioSindicato`: los que el afiliado envió. Y como
  `/api/reportar` escribe también un `EnvioSindicato`, **todo lo de
  Reportes ya estaba en Cotizantes**.
- La tabla con TODOS los recibos verificados, enviados o no, ya existía:
  `ReciboVerificado`, con `enviado_sindicato` y `estado` OK /
  CON_DISCREPANCIAS. La lista nueva no pidió datos nuevos, solo otra forma
  de mostrarlos.

`Reporte` y `EnvioSindicato` no se tocaron: se siguen escribiendo y
`EnvioSindicato` sigue siendo la prueba de afiliado cotizante (art. 21 bis
Dto 407/2026). Lo que desapareció es su pestaña.

### Por qué la lista se pide paginada y no viaja en el HTML

Las dos listas viejas se renderizaban enteras dentro de `/admin`, con el
detalle de cada recibo escondido en una fila oculta. Con `ReciboVerificado`
eso son miles de filas (el lote de un sindicato tiene 5.000) en cada carga
del panel. Ahora `/admin/reportes/lista` devuelve de a 50, se pide recién al
abrir la pestaña, y el modal "Ver" pide un solo recibo a
`/admin/reportes/recibo/{id}`. De paso, el HTML del panel ya no lleva
ningún recibo adentro.

### Privacidad: en el SQL, y también en la búsqueda

`dashboard.listado_reportes` saca CUIL, nombre y CUIT del empleador con un
`CASE WHEN r.enviado_sindicato`, igual que el explorador del Panel. Lo que
no era obvio: **la búsqueda por CUIL o por nombre busca SOLO entre los
enviados**. Si buscar "27422222228" trajera la fila anónima de ese CUIL, el
filtro mismo la identificaría. La pantalla lo aclara debajo de los filtros.

El modal usa `dashboard.detalle_recibo`, el mismo del Panel, y la limpieza
del JSON guardado quedó en una sola función, `anonimizar_detalle`: borra
nombre, CUIL, legajo y fecha de ingreso del empleado y **el empleador
entero** (antes el Panel dejaba la empresa). Una sola implementación porque
la primera pantalla que anonimizara a su manera y se olvidara un campo lo
dejaría pasar.

### La compuerta de la cláusula, y qué queda afuera de ella

Decisión de SDN: **los números, conteos y gráficos del Panel cuentan todo**,
enviado o no, como hasta ahora; lo que se ve fila por fila, anonimizado. La
cláusula recorta solo las filas: sin ella, ni Reportes ni el explorador del
Panel muestran recibos no enviados, y el modal responde 404. La lista dice
cuántos quedaron afuera, para que el sindicato sepa que existen y por qué no
los ve.

La cláusula vive en `Sindicato` (`clausula_confidencialidad`, más
`clausula_aceptada_en` y `clausula_aceptada_por`) y solo la marca
plataforma. **Exige el contrato cargado**: un tilde sin el papel firmado no
le da a nadie los recibos. Quién y cuándo se escriben solo al PASAR a
aceptada --volver a guardar la ficha no reescribe la fecha-- y se borran al
desmarcarla; los dos movimientos quedan además en `LogPlataforma`. El
contrato va en bytes en la base (PDF o imagen, hasta 15 MB) y lo sirve
`/plataforma/sindicato/{id}/contrato`, que exige sesión de plataforma: no es
público como el logo.

### Permisos

La sección `cotizantes` salió de `permisos.SECCIONES`. La migración
`c9e4a2f7b815` pasa cada permiso de área y cada ajuste individual
(agregar o bloquear) de `cotizantes` a `reportes`, sin duplicar filas: nadie
gana ni pierde acceso a esos recibos. La lista respeta además el alcance de
seccional (`db.alcance_seccional`) dentro de la consulta, cosa que las dos
listas viejas no hacían.

### Lo que sigue

Próximo sprint: en el primer uso, el afiliado acepta términos y condiciones
que le dicen que sus recibos llegan al sindicato anonimizados, y con nombre
solo si los envía él.

## Enmascarado, bloque 1: qué se tapa (2026-09-24)

Paso cero del motor v2 (`PLAN_ENMASCARADO.md`). El bloque 1 es el módulo que
decide qué se tapa, `enmascarado.py`, puro y sin tocar la app: recibe
"palabras con posición" y devuelve las cajas a tapar, el CUIL y el CUIT
leídos, y la imagen tapada con un rótulo gris ("CUIL OCULTO"). `lectores.py`
trae por ahora solo el PDF digital (`pypdfium2`); el OCR de fotos es el
bloque 2.

### Lo que enseñó el recibo digital ficticio

Se armó con reportlab un recibo con capa de texto (identidad inventada:
nombre con acentos y Ñ, CUIL y CUIT con verificador válido, CBU, dos
páginas) porque los 10 sintéticos son todos imágenes. Encontró dos cosas que
los sintéticos no mostraban:

- **El lector partía los números.** `30-71234567-1` salía como tres
  palabras: la caja de un guion mide un punto de alto y el corte por hueco
  usaba esa altura. Se usa la caja "amplia" de cada carácter
  (`get_charbox(loose=True)`).
- **Palabra por palabra no alcanza.** Aun con el lector arreglado, un PDF
  trae "Apellido y Nombre:" como tres palabras y un OCR puede partir un CUIL
  en tres cajas. El módulo trabaja por **frase**: palabras contiguas de una
  línea, cortadas en los huecos grandes para que dos columnas no formen un
  número.

### Otras decisiones

- **La tabla de conceptos no tiene rótulos**: "A CUENTA DE FUTUROS
  AUMENTOS" no es una cuenta bancaria. La tabla arranca en una FILA de
  títulos de columna (dos o más) y no en cualquier frase que diga "haberes":
  "RECIBO DE HABERES" del encabezado apagaba todos los rótulos.
- **El valor de un rótulo está en la primera fila de abajo, no en la
  segunda**: en el sintético, "Categoria" quedaba más centrada bajo
  "Apellido y nombre" que el nombre mismo.
- **Lo que se tapó por rótulo se aprende** y se busca en el resto del
  documento (el nombre se repite al pie para la firma). Con eso el caso del
  aprendizaje del admin, sin nada conocido de antemano, tapa lo mismo que el
  del afiliado.
- **Un importe nunca se tapa**, venga del detector que venga.
- El verificador de CUIL/CUIT es lo que deja tapar un número de 11 cifras
  sin rótulo; el CUIL de los sintéticos (27-99999999-9) tiene verificador
  inválido y se tapa por el rótulo o por ser el de la sesión.

### Resultado

`test_enmascarado.py`, 53 tests: con y sin datos conocidos, en el digital y
en los 10 sintéticos se tapa **exactamente** la identidad (nombre, CUIL, DNI,
legajo, cuenta, CUIT, razón social), ningún importe ni concepto, y el
control de fuga da vacío. Las palabras de cada recibo están en
`datos_prueba/enmascarado/*.json` (los PDF sintéticos no se versionan: 2 MB
cada uno); se regeneran con `datos_prueba/enmascarado/generar.py`.

### Lo que condiciona al bloque 2

**El OCR completo de una página es lento**: RapidOCR tardó 10 a 16 s por
página en una notebook de 8 núcleos y 35 s con un solo hilo. Detectar dónde
hay texto cuesta 1,3 s; lo caro es LEER las ~136 cajas (el modelo que trae
el paquete es el chino, con más de 6.600 caracteres). Así no entra en los 3 s
del plan. El bloque 2 tiene que leer solo lo necesario (el encabezado, no la
tabla) y/o usar un modelo latino más liviano, y medirlo antes de enchufar
nada. El PDF digital no tiene este problema: sus palabras salen del archivo
en milisegundos.

## Enmascarado: el OCR de las fotos es Tesseract, sin Docker (2026-09-24)

El plan (C2) elegía RapidOCR porque Tesseract "es un programa del sistema y
el Render nativo no deja instalarlo". Medido, RapidOCR no llegaba al límite
de 3 s por foto, y SDN rechazó ajustar el límite apostando a que llegaran
pocas fotos. Se buscó otra solución antes que pasar el servicio a Docker.

**`tesserocr` publica ruedas para Linux que traen Tesseract 5.5.1 adentro**
(`libtesseract` y `libleptonica` empaquetadas, 5,5 MB): se instala con `pip`
en el Render nativo, sin `apt` y sin Docker. Se verificó en un contenedor
`python:3.12.8-slim-bookworm` pelado (Debian 12, lo mismo que el Render
nativo), sin instalar nada del sistema. Le falta solo el idioma:
`spa.traineddata` de `tessdata_fast` (2,3 MB). No hay rueda para Windows:
en una PC de desarrollo con Windows el camino de las fotos se prueba en
Docker.

### La medición (contenedor con `--memory=512m`, 10 sintéticos + el digital)

Los tiempos de reloj en la notebook variaron hasta 4 veces entre corridas
(la máquina estaba ocupada con otras cosas), así que el número que vale es el
**tiempo de CPU por página**, que no depende de qué más corre:

| Motor | CPU por página | Memoria del proceso |
|---|---|---|
| RapidOCR, modelo chino, página entera | ~21 s (notebook, 1 hilo) | — |
| RapidOCR, latino v5, sin leer la tabla | 3,4–3,8 s | 256–305 MB |
| **Tesseract, página entera** | **0,7 s** | ~128 MB |

Con 1 CPU (producción) una foto suma ~0,7 s; con medio núcleo (Pruebas),
~1,4 s. El modelo de Tesseract ocupa ~20 MB por proceso, no los 200 que
estimaba el plan. El modelo latino cuantizado a 8 bits se descartó: más
lento y dejó escapar el nombre. Leer "sin la tabla" (reconocer las filas de
conceptos por geometría y no leerlas) le sirvió a RapidOCR pero no a
Tesseract, que analiza la página dos veces para eso.

### Lo que cambió en el módulo

Tesseract lee "CUIL N" como **"CUILN"**: el rótulo acepta ahora la N pegada.
Con eso, en los 11 recibos se tapa exactamente la identidad y el control de
fuga da 0, con y sin datos conocidos.

### Docker, por si alguna vez hace falta

Se relevó qué implicaría: Render permite cambiar el runtime de un servicio
existente a Docker (conserva URL, variables y base); hay que mantener un
`Dockerfile` (y las actualizaciones del sistema base pasan a ser nuestras),
`render_admin.py` cambia los workers en el "Start Command", que en Docker
es el "Docker Command", y el cambio se hace dos veces (Pruebas y Demo).
Con `tesserocr` no hace falta.

## Enmascarado, bloque 2: los lectores, y el enmascarado pasa a "mejor esfuerzo" (2026-09-24)

### La definición de SDN

Antes de este bloque SDN fijó el objetivo, y cambió dos reglas del plan: el
análisis de recibos tiene que ser lo más preciso, confiable y viable en
tiempo y recursos; tapar los datos personales es un agregado a la
confidencialidad que ya existe, **no una condición**. No debe entorpecer ni
demorar ni ser cuello de botella; se tolera la fuga eventual de un CUIT o un
nombre ("no construimos una jaula de acero": el compromiso es el mejor
esfuerzo), y **un dato que no se pudo tapar no es razón para no analizar el
recibo**: a lo sumo queda un registro. Eso reemplaza la línea roja 2 ("si el
enmascarado no está seguro, el recibo no sale") y el §6 entero del plan
(reintento con imagen mejorada, pedir otra foto, E-RECIBO-05/E-APORTE-04).
Quedó en "Decisiones tomadas" de CLAUDE.md. La verificación de pertenencia
NO se relaja: un CUIL ajeno leído localmente corta como hoy (E-RECIBO-04).

### Lo que se construyó

`lectores.py`: el PDF digital con `pypdfium2` y la foto con Tesseract
(`tesserocr`). La lectura de una foto **nunca espera ni levanta
excepciones**: devuelve el motivo ("sin_ocr", "sin_lugar", "tiempo",
"error") y quien llama manda sin tapar y registra.

- **Cupo que no hace fila** (`ENMASCARADO_CUPO`, 2 por proceso): la foto que
  no entra vuelve al instante con "sin_lugar". Es a propósito distinto del
  cupo del Panel Sindical, que espera 2 s: acá esperar sería demorar el
  análisis por un agregado.
- **Tiempo máximo** (`ENMASCARADO_OCR_MS`, 4000): lo corta Tesseract mismo
  (`Recognize(timeout)`), no un hilo aparte.
- **Un hilo por lectura** (`OMP_THREAD_LIMIT=1`, antes de cargar Tesseract)
  y sin buscar texto invertido.
- **La foto se lee achicada** a 2000 px de lado y las cajas vuelven en
  píxeles de la original. **Y derecha**: `abrir_imagen` aplica la rotación
  del EXIF, porque al volver a codificar la imagen tapada ese dato se pierde
  y la IA recibiría la foto acostada.
- El idioma (`spa.traineddata`, `tessdata_fast`, 2,3 MB) va en
  `data/tessdata/`, versionado. En Windows no hay rueda de tesserocr: el OCR
  queda "sin_ocr" (se tapa solo el PDF digital) y se prueba en Docker.
- Los datos de prueba de los sintéticos se regeneraron con Tesseract (el
  lector de la app, no RapidOCR). El CUIT admite ":" como separador: así lee
  Tesseract a veces el guion.

### La tabla del §5 (contenedor Debian 12, 512 MB)

| | 1 núcleo | ½ núcleo (Pruebas) | Límite |
|---|---|---|---|
| PDF digital, 2 páginas, p95 | 0,14 s | 0,45 s | 0,3 s |
| Foto de 1 página, p95 | 0,80 s | 2,28 s | 3 s |
| Modelo cargado | +9 MB | +9 MB | 250 MB |
| Por lectura | +10 MB | +10 MB | 60 MB |
| Resto de la app durante 10 fotos a la vez, p95 | 3 ms | 47 ms | sin demora |

Con 10 fotos a la vez se leen 2 (el cupo) y 8 vuelven sin tapar en 0 ms.
El PDF de dos páginas con medio núcleo pasa el límite (0,45 s contra 0,3 s:
es pasar dos páginas a imagen); con un núcleo sobra.

Tests: `test_lectores.py` (11; los dos de Tesseract real se saltean en
Windows) y `test_enmascarado.py` (54). En Linux corren los 65.

### Ráfagas: presupuesto de 5 s y un lector por proceso (2026-09-24)

Con el cupo que no esperaba, una ráfaga de 10 fotos dejaba 8 sin tapar: más
que una excepción. SDN extendió el criterio a **5 s por foto** y pidió
mirarlo además en Pruebas. Quedó así:

- **Presupuesto** (`ENMASCARADO_PRESUPUESTO_MS`, 5000): lo máximo que una foto
  suma, fila más lectura. Hasta `ENMASCARADO_ESPERA_MS` (3000) esperando un
  lector libre; lo que queda es para leer (nunca menos de 1 s). Pasado el
  presupuesto, sale sin tapar y se registra.
- **Un lector por proceso** (`ENMASCARADO_CUPO` = 1). Medido en un
  contenedor con 4 núcleos y 4 procesos (la forma de Render: un proceso por
  núcleo): ráfaga de 10, **10 tapadas** en 3,3 s como máximo con 1 lector
  contra 8 con 2; ráfaga de 20, 12 contra 2. Con dos lectores en el mismo
  núcleo cada lectura pasó de 0,8 s a 2,6 s de CPU: no leen más, se estorban.
- La configuración de producción que dejaron las pruebas de estrés (web en
  2 instancias de 4 CPU, 8 procesos) reparte una ráfaga de 20 en 2 o 3 fotos
  por proceso, la misma proporción que la ráfaga de 10 sobre 4 procesos.
- **Lo que queda para Pruebas**: con medio núcleo y un proceso, una ráfaga
  deja fotos sin tapar (por capacidad: ~1,3 fotos por segundo por núcleo).
  Lo mide el modo sombra (bloque 5) con datos reales, y el número de la
  notebook no se usa para proyectar: con todos sus núcleos ocupados la CPU
  por lectura se triplica.

## Enmascarado, bloque 3: el enganche en la app (2026-09-24)

`preparacion.py` es la capa entre las rutas y los dos módulos del
enmascarado: elige el camino (PDF con texto, PDF escaneado, foto), arma la
imagen que viaja, rearma la identidad en lo que devuelve la IA y deja el
registro. Variable `ENMASCARADO`:

- **`apagado`** (default): no se hace nada. La llamada a `extraer()` queda
  idéntica a la de siempre (lo verifica `test_preparacion.py`), así que los
  tests que simulan la IA siguen valiendo tal cual y nada cambia en ningún
  entorno hasta prender la variable.
- **`sombra`**: se calcula todo y se registra, pero viaja el original, y un
  recibo ajeno solo se anota. Es para medir en Pruebas sin tocar a nadie.
- **`activo`**: viaja la imagen tapada, la IA recibe un aviso (las zonas
  grises son intencionales: null en esos campos y no es adulteración) y la
  identidad vuelve con lo leído acá.

Las cuatro salidas hacia la IA: el recibo (`/api/leer`), el comprobante de
ARCA (`/api/aportes`) y el aprendizaje del admin (`/admin/aprender`, sin
nada conocido: patrones y rótulos). El banco de pruebas de plataforma se
toca en el bloque 4.

### Decisiones del bloque

- **El recibo ajeno se corta ANTES de la IA** (E-RECIBO-04 / E-APORTE-03):
  ni se paga la lectura ni sale el documento. Pero solo con un CUIL ajeno de
  **dígito verificador válido** (`enmascarado.pertenece`): un dígito mal
  leído por el OCR no puede rechazarle a nadie su propio recibo. Con "no se
  sabe" el recibo sigue y los chequeos de siempre sobre lo que devuelve la
  IA siguen en pie.
- **La identidad se rearma con lo leído en el documento, no con la base**:
  el CUIL y el CUIT del recibo (con pluriempleo el CUIT guardado puede no ser
  el del recibo, y de ese CUIT dependen los conceptos por empleador); el
  nombre, de `CuentaTrabajador` si se lo encontró en el recibo; la razón
  social, del empleador cargado en el sindicato por ese CUIT o, si no está,
  de lo leído (una sola vez: el logo y la firma repiten texto). Solo se
  completa lo que la IA devolvió vacío o como "OCULTO".
- **Si la IA marca el rótulo gris como adulteración**, esa alerta no vale.
  Una alerta real (otro motivo) sigue en pie.
- **Registro sin datos personales**: tabla `registroenmascarado` (migración
  `e5b2c8d4f1a7`): modo, camino, motivo, si se tapó, cajas, fugas, si se
  encontró el CUIL, pertenencia y tiempos. Nunca levanta: ni una tabla
  faltante puede frenar un recibo.
- **La foto viaja derecha** (EXIF) y con 3000 px de lado como mucho; un PDF
  tapado viaja como PNG de la primera página, igual que hoy.
- El lector de fotos se precarga al arrancar si el modo no es `apagado`.

Tests: `test_preparacion.py` (18: modos, caminos, archivo roto, rearmado, el
aviso, y las rutas de punta a punta con la IA simulada: apagado idéntico,
activo tapa y rearma, ajeno cortado sin llamar a la IA, sombra no cambia
nada, un error del enmascarado no frena el recibo). Probado además el camino
de fotos con Tesseract real en Linux: 17 zonas tapadas, 0 fugas, 1,3 s.
Trabajador 0.42.01, Admin 0.46.01.

### Sin módulo 11, por ahora (2026-09-24)

SDN: por ahora no se valida el dígito verificador de CUIL/CUIT; queda en
BACKLOG.md para cuando se avance. Y ninguno de los CUIL/CUIT de la demo lo
cumple, así que el enmascarado dejó de depender de él en los dos lugares
donde lo usaba:

- **Detectar**: un número con formato de CUIL/CUIT (con separadores y
  prefijo válido) se tapa aunque no cumpla el verificador. Once cifras
  pegadas y sin rótulo siguen necesitándolo: podrían ser un importe
  (`enmascarado.parece_cuil`).
- **Recibo ajeno**: en vez del verificador, el CUIL leído tiene que diferir
  del de la sesión en **3 dígitos o más** (`distintos_de_verdad`). Un error
  del OCR cambia uno, rara vez dos: a esa distancia es el propio mal leído y
  el recibo sigue.

## Enmascarado, bloque 4: tapar no cambia la lectura (2026-09-24)

El criterio del plan era "cero diferencias en importes y en la clasificación
de cada línea, con y sin enmascarado". Se midió con la IA real
(`medicion_enmascarado/medir.py`, resultado en `RESULTADO.md`): cada recibo
leído tres veces con el mismo modelo (claude-sonnet-4-6) -- original, tapado
con la identidad conocida y tapado sin conocidos --, sobre los 10 sintéticos
(fotos: OCR con Tesseract) y el digital ficticio (texto del PDF). 33
llamadas.

- **Totales, cantidad de líneas, período y categoría: iguales en los 11.**
- **Identidad rearmada igual a la que leyó la IA en el original** (CUIL,
  CUIT, nombre, legajo, empleador) en los 11.
- **Ninguna alerta de adulteración** por el rótulo gris.
- **3 líneas distintas, siempre la misma**: "SEGURO OBLIGATORIO - DGI"
  (importe fijo de $380), clasificada a veces como `aporte_trabajador` y a
  veces como `otro`, en los dos sentidos. Control: el **original sin tapar
  leído tres veces** también cambia (`aporte / otro / otro`). Es la
  variación del propio modelo sobre una línea ambigua, no efecto del tapado.

Criterio cumplido: cero diferencias atribuibles al enmascarado.

### El banco de pruebas, con el documento tapado

En `/plataforma` → Uso de IA → Banco de pruebas, la casilla "Comparar
también con el documento tapado": cada modelo lee el archivo dos veces y el
tapado queda en la columna de al lado ("Claude Sonnet 4.6 — tapado"), así la
tabla línea por línea dice si tapar cambió algo. Debajo, **"Así lo recibe la
IA"**: el camino (PDF con texto, PDF escaneado, foto), las zonas, las fugas,
el tiempo del tapado y la imagen tal cual viaja. La versión tapada vuelve
rearmada, como en las rutas de verdad. Plataforma 0.38.01.

### El signo solo ya no es una diferencia

En una prueba real del banco, el original transcribió los descuentos en
positivo (como figuran en la columna Deducciones) y el tapado con signo
menos: la tabla marcaba 4 de 8 líneas en rojo con la misma clasificación.
El validador usa el valor absoluto de cada descuento, así que
`comparar_lineas` ya no cuenta el signo como diferencia -- mismo criterio que
un CUIT con o sin guiones. Afecta también la comparación entre modelos.

Las dos variaciones del modelo (la clasificación de "SEGURO OBLIGATORIO" y
el signo de los descuentos) quedaron en BACKLOG.md para el motor v2: son
exactamente el tipo de imprecisión que la confianza por renglón y el
catálogo maestro tienen que resolver.

## Enmascarado, bloque 5: en Pruebas en modo sombra, y la pantalla de registros (2026-09-24)

PR #66 mergeado a `main`: Pruebas corre el enmascarado en **modo sombra**
(`ENMASCARADO=sombra`, cargada en el servicio `mitrabajo-pruebas` con "Save
only" para que la tomara el deploy del merge). Al arrancar, el log dice
`[enmascarado] modo sombra, OCR listo`: Tesseract se instaló con pip en el
Render nativo, sin Docker, como se había medido. En sombra a la IA le sigue
llegando el original; cada documento queda anotado en `registroenmascarado`.

El CI encontró algo que en la PC no se veía: **su servidor no tiene
poppler**, así que un test que prepara un PDF original con `pdf2image` falla
ahí. Los tests del banco ahora simulan esa preparación.

### La sub-pestaña "Enmascarado" de Uso de IA

En `/plataforma` → Uso de IA → **Enmascarado**: el modo que rige en el
servidor y si hay lector de fotos; indicadores (documentos, porcentaje
tapado --en sombra, "se habría tapado"--, sin tapar, con fugas, recibos
ajenos detectados, tiempo mediano y p95); una tabla por camino (PDF con
texto, PDF escaneado, foto) con su porcentaje tapado, tiempos y espera p95;
**por qué no se tapó**, con lo que significa cada motivo ("lector ocupado"
es capacidad; "se pasó de tiempo", el presupuesto de 5 s); y la lista de
documentos con filtros por tipo, camino y resultado. Como Consumo y costo,
los números acompañan a los filtros y se calculan en la pantalla sobre las
filas que manda el servidor (las últimas 3.000; se listan 300).

El `resultado` lo resuelve el servidor (`db.registros_enmascarado`) porque
en sombra nada viaja tapado: "tapado" (activo), "se habría tapado" (sombra,
se leyó bien y había qué tapar) o "sin tapar". Plataforma 0.39.01.

**Tesseract se importa en el hilo principal.** El CI del PR de la pantalla
falló en las cuatro partes con `ValueError: signal only works in main
thread`: la pantalla de plataforma preguntaba si había lector de fotos y
eso importaba `tesserocr` por primera vez desde el pool de hilos de FastAPI,
cosa que en Linux revienta. En Render no se notaba porque la precarga del
arranque ya lo había importado, pero dependía de eso. Ahora `lectores.py`
lo importa al cargarse (cuando main arranca, en el hilo principal) y si
falla queda "no disponible"; `ocr_disponible()` ya no importa nada. Test:
preguntar desde otro hilo no revienta.

### Pruebas en modo activo, y el diagnóstico con imágenes (2026-09-24)

Con el banco de pruebas corrido en Pruebas (PDF digital, escaneado y foto:
cero diferencias con y sin tapar, 0 fugas, 0,4 / 2,1 / 1,5 s de tapado con
medio núcleo) y dos recibos reales de SDN (PDF y foto) tapados sin fugas,
**Pruebas pasó a `ENMASCARADO=activo`** ("Save and deploy" en Render; el
arranque dice `[enmascarado] modo activo, OCR listo`). Volver atrás es
cambiar la variable: no hay código de por medio.

La foto de SDN tuvo 5 zonas tapadas contra 9 del PDF, y el registro no
permite saber por qué: a propósito no guarda nada del documento. SDN pidió,
**transitoriamente y solo para esta etapa de pruebas y diagnóstico**,
guardar la imagen original y la enviada a la IA y verlas desde el listado:

- Tabla aparte, `imagenenmascarado` (migración `f3a9d1c6b2e8`): el
  registro sigue sin datos personales y vaciar las imágenes es vaciar una
  tabla.
- **Solo en `local` y `pruebas`**, y solo con
  `ENMASCARADO_GUARDAR_IMAGENES=1` (`preparacion.guardar_imagenes_habilitado`):
  en demo/prod no se guarda aunque alguien cargue la variable, y las rutas
  de las imágenes responden 404 fuera de local/pruebas aunque hubiera filas.
- JPEG de 1600 px como mucho; **vencen a los 7 días** (se purgan al guardar
  la siguiente) y el botón "Borrar todas las imágenes" vacía la tabla.
- En la lista de la sub-pestaña Enmascarado, "Ver" abre las dos lado a lado
  (`/plataforma/enmascarado/{id}`), con sesión de plataforma.
- Nunca frena el recibo: si falla el guardado, se anota en el log y sigue.

**Cuando termine la etapa de diagnóstico, se saca** (tabla, rutas y
variable). Plataforma 0.40.01.

### La primera foto real que falló, y por qué (2026-09-24)

Con el diagnóstico de imágenes, SDN vio que en la foto de su recibo de AEFIP
(en modo activo) quedaban a la vista el CUIL, el legajo, el número de cuenta
y "SANDRO", del nombre. La primera sospecha (poca resolución) era
**falsa**: el navegador mostraba la imagen achicada; en la foto el recibo
llena el cuadro y la letra se lee bien. Las causas reales, reproducidas con
la foto original:

- **Los logos de agua "AFIP" impresos encima del encabezado** hacen que el
  OCR lea `20202790414` donde dice `...411` y "CUL" donde dice "CUIL Nº", y
  "Legajo" como "2".
- **Las líneas se armaban comparando con la palabra anterior**: en una foto
  apenas torcida, una caja alta de ruido unía dos filas, y "Datos de la
  Cuenta Bancaria" con "Sucursal - Nro. Cuenta" salían en una sola frase
  entremezclada. Ahora una palabra entra a la línea por la distancia a su
  centro promedio, medida con el alto típico de la letra.
- **Un signo suelto después del rótulo** ("Nro. Cuenta >") se tomaba como su
  valor y no se buscaba el de abajo. Ahora se ignora.
- **El dibujo**: SANDRO estaba marcado para tapar, pero la unión de cajas
  vecinas se quedaba con el borde izquierdo de la caja equivocada cuando la
  foto torcida las traía desordenadas. SANDRO quedaba a la vista aunque el
  análisis dijera "tapado". Ahora se une por ambos bordes.

Y tolerancia para lo que el OCR lee a medias: el rótulo "CUL"; **el CUIL de
la sesión con hasta dos dígitos mal leídos** se reconoce como propio;
**una letra de diferencia en partes del nombre de 6+ letras** (con 5,
"JULIA" y "JULIO" chocaban -- lo encontró un sintético con el período en
julio); y **la fila de la identidad**: en la línea del nombre o del CUIL, un
número de 4+ cifras que no es fecha, año ni importe se tapa como legajo.

Con la foto original: 10 zonas tapadas (nombre completo, CUIL, legajo, DNI,
cuenta, CUIT del empleador), 0 fugas, 0,9 s. La idea de SDN de subir el
contraste (blanquear los grises del logo) se probó: el CUIL se lee perfecto,
pero según el umbral se pierden el legajo, la cuenta o parte del nombre; el
blanco y negro propio de Tesseract rinde mejor en conjunto. Queda como
alternativa. Tests nuevos con datos ficticios de la misma forma (65 en
`test_enmascarado.py`). Trabajador 0.42.05.

### Enfoque mixto y tapones más grandes (2026-09-24)

SDN advirtió que se estaba ajustando para un recibo y que vendrán otros
formatos. Se compararon tres estrategias -- detectar la identidad (la de
hasta hoy), tapar por defecto fuera de la tabla, y un mixto -- y SDN eligió
probar el **mixto**: tapar alrededor de lo ya encontrado (la frase del
nombre entera y los números de la fila de la identidad), con una lista
blanca de lo que la IA necesita (fechas, períodos, años, importes). Tapar
por defecto quedó descartado por ahora: más protector, pero si el límite de
la tabla se detecta mal se tapan conceptos, y eso pega en el objetivo
principal. **La ficha rectora es `docs/ENMASCARADO.md`.**

Tapones: margen proporcional al alto de la letra (en una foto torcida
asomaban los bordes del dato) y color configurable (`ENMASCARADO_COLOR`,
rojo en Pruebas a pedido de SDN). Lo que se tapa por la fila de identidad
dice "DATO OCULTO": no se sabe si es el legajo o un código interno.

**Medido con la IA real** (12 recibos, incluida la foto real): totales,
líneas, período, categoría e identidad iguales; ninguna alerta de
adulteración con tapones rojos. **Hallazgo abierto**: "A cuenta futuros
aumentos" dio `remuneracion` 4/4 en el original y 3/4 (rojo) y 2/4 (gris)
tapado. No es el color. Muestra chica, pero es el riesgo que importa: se
mide sobre un conjunto variado antes de llevar esto a la demo.
`medicion_enmascarado/medir.py` ahora acepta fotos y recibos reales con
`--conocidos-archivo` (que no se versionan). Trabajador 0.43.01.

### La regla de certeza: "CUIT OCULTO" en la pantalla de confirmar (2026-09-24)

SDN subió en Pruebas la misma foto real y la pantalla de confirmar mostró
"CUIT OCULTO" en lugar del CUIL. Mirando la imagen guardada (registro 11)
aparecieron dos cosas. El OCR de Pruebas leyó mal el CUIL: la fila de la
identidad lo tapó como "DATO OCULTO" y ya no se pudo volver a poner, así que
la IA devolvió el rótulo y ese texto llegó a la pantalla. Además leyó el CUIT
`33-69345023-9` como `39-69945023.9`: se tapó por su formato y el recibo se
rearmó con el CUIT equivocado. Ese número mal leído cumplía el verificador de
casualidad, cosa que pasa una vez de cada once.

La regla que salió, general y no para este recibo: **un CUIL o un CUIT se tapa
solo si después se puede volver a poner con certeza**, porque la evaluación
los usa (el CUIL para saber si el recibo es de quien lo sube, el CUIT para
elegir los conceptos del empleador). Hay certeza en tres casos:
- es el de la sesión, aunque tenga hasta 2 dígitos mal leídos;
- es un CUIT conocido. `db.cuits_conocidos` junta los del empadronamiento y
  los de los recibos anteriores de la persona y, para el aprendizaje, los del
  sindicato. También con 2 dígitos de tolerancia, pero si dos conocidos
  quedan igual de cerca no se elige ninguno;
- el número tiene un prefijo que existe (20/23/24/25/26/27/30/33/34) y el
  verificador válido (`enmascarado.leido_con_certeza`). Así el módulo 11
  sirve para probar que se leyó bien, no para validar el número (sigue en
  BACKLOG.md).

Si no hay certeza, el número queda a la vista y la IA lo lee como siempre.
Igual queda anotado como leído, para cortar un recibo ajeno. La fila de la
identidad ya no tapa números de 10 cifras o más, el control de fuga reclama
solo lo que había que tapar y el rearmado del CUIL usa solo uno que se tapó
con certeza.

Probado con la IA real (claude-sonnet-4-6) sobre la imagen del registro 11 y
la foto original, conociendo el CUIT y sin conocerlo: las cuatro veces
salieron el CUIL 20202790411 y el CUIT 33693450239. Trabajador 0.43.02,
Admin 0.46.03 (aprendizaje).

## CUIL/CUIT con módulo 11: el número nace válido y no se cambia por partes (2026-10-10)

Primera medida de la serie para regularizar las observaciones de XSANDERS
(XSK). Plan acordado decisión por decisión en `PLAN_CUIT_MOD11.md`; lo
ejecutó un equipo de agentes coordinado por Code: tres de desarrollo en
paralelo (herramienta de regularización; números de la demo; puertas de
alta), dos de QA y un revisor general.

**Por qué en este orden.** Exigir el verificador sin más dejaba inválida a
casi toda la base: ninguno de los CUIL/CUIT de la demo lo cumplía y los
testers cargaban números inventados. Primero se identifica, después se
convierte, y recién entonces se exige.

**Una sola implementación** (`cuit.py`, puro). El enmascarado tenía su
propia copia del cálculo y `_norm_cuil` estaba copiado en `main.py` y
`validador.py`; ahora todos delegan, y `test_cuit.py` falla si un .py vuelve
a escribir los pesos. `normalizar` deja solo dígitos ASCII: con `\D` pasaban
los de ancho completo ("２０"), que `int()` acepta y ninguna búsqueda por
texto vuelve a encontrar. El navegador tiene su espejo (`static/cuit.js`),
cortesía y no control, comparado con el de Python por un test que lo corre
en Node contra 800 números.

**Dónde se exige (D2).** Donde un número NACE: altas del panel, carga
masiva (la línea inválida queda afuera y se cuenta aparte), alta de usuario
del panel y de plataforma, alta y edición del CUIT del sindicato, datos del
usuario de plataforma, y los dos registros (afiliado y empresa) antes de
buscar en el padrón. Donde se REFERENCIA uno que ya existe —los logins, el
reset de clave, los criterios de notificación, los filtros— se busca tal
cual: los miles de CUIL sintéticos de los lotes no cumplen el verificador y
quedan así, y tienen que seguir entrando. `test_cuit_puertas.py` recorre con
`ast` toda ruta POST que reciba un CUIL/CUIT y falla si no está clasificada.
Un texto sin dígitos en un CUIT opcional ("abc") pasaba como campo vacío;
QA lo encontró y ya no.

**El número no se cambia desde una edición (E-IDENT-03).** Apareció al
revisar el trabajo del desarrollador de las puertas: el formulario de
edición de afiliado y de empleador dejaba cambiar el CUIL/CUIT, y eso
cambiaba UNA tabla. La persona quedaba separada de su cuenta (la clave, la
foto), de sus recibos, sus trámites y sus otros empadronamientos, y
`guardar_datos_personales` le creaba una cuenta nueva sin clave. Ya pasaba
antes, pero con el verificador nuevo un admin iba a tener todos los motivos
para "corregir" el número justo ahí. Ahora el campo queda de solo lectura
en la edición y el servidor lo frena aunque se arme el POST a mano.

**La demo con números válidos** (`identificadores_demo.py`). Los nuevos
conservan los diez primeros dígitos con el verificador correcto, salvo el
admin de la UOM: `20111111110` y `20111111119` (Juan Molina) se corrigen los
dos a `20111111112`, y como el operador se vincula al padrón por CUIL, la
corrección ciega lo habría fusionado con el afiliado. Es el caso que dio la
regla de colisiones (D4). El mapa vive en un módulo propio porque
**`cargar_demo.py` carga la demo al importarse** (no tiene
`if __name__ == "__main__"`): si la herramienta lo hubiera importado para
leer una constante, habría borrado y recreado la demo de la base contra la
que corría.

**La herramienta** (`regularizar_cuit.py`). Su `INVENTARIO` es la lista de
dónde vive un CUIL/CUIT: 32 lugares entre columnas de texto y JSON, con lo
que se excluye a propósito y por qué (las bitácoras dicen lo que pasó con el
número de ese momento y no se reescriben; la traza nueva,
`CambioIdentificador`, permite seguirlas). Un test falla si aparece una
columna con `cuil`/`cuit` en el nombre, o cualquier columna JSON, sin
decidir. Clasifica cada número inválido por origen —`demo` (el nuevo exacto
del mapa), `manual` (se corrige), `lote` (la regla de cada generador; no se
toca), `lectura` (solo lo leyó la IA de un documento: no se "corrige" lo que
dice un papel)— y marca colisiones con una alternativa. La conversión es
todo o nada: valida todo antes del backup, toma un candado de escritura,
reescribe columnas y JSON en el formato que tenían, y antes del COMMIT
verifica que cada nuevo tenga exactamente las apariciones que tenía el
viejo y que ningún otro número haya cambiado.

**Lo que encontró QA sobre la base "como Pruebas"** (demo vieja + lotes +
datos cargados a mano con las rutas reales del código viejo): diff celda por
celda contra el backup restaurado, 0 diferencias colaterales; 31 relaciones
por texto idénticas antes y después; las 422 páginas del admin iguales con
el código viejo sobre la base vieja y el nuevo sobre la convertida. Y una
ventana real: un pedido que pasó el chequeo de sesión antes del COMMIT
escribe después con el número viejo. Para eso la herramienta "completa" una
conversión ya registrada en la traza (motivo `RESTO`), lo único que acepta
con el número nuevo ya ocupado. De paso salió **H-0021**: reportar y enviar
al sindicato toman el CUIL y el id del recibo del cuerpo del pedido, así que
un afiliado podía marcar como enviado el recibo de otro.

**Lo que encontró la revisión general**, después de QA: tres puertas más
por donde nacía un CUIT confirmado sin verificador —aplicar el aprendizaje,
importar los CUIT de los conceptos como empleadores y confirmar un concepto
pendiente, todas con el CUIT que leyó la IA—, ahora cerradas y vigiladas por
un test que falla si una función de `main.py` o `db.py` escribe un CUIL/CUIT
sin estar clasificada como puerta o como derivado; los criterios de
notificación por CUIL o CUIT comparaban el texto tal cual, así que
`30-11122233-5` no encontraba a quien tenía `30111222335` (ahora se compara
normalizado de los dos lados); dos tests de la herramienta fallaban con
`ENTORNO=pruebas`, que es lo que pone el CI; y no había forma de corregir un
número VÁLIDO pero de otra persona (ahora `--permitir-validos`). Además la
herramienta se niega a escribir en un entorno distinto del de la planilla,
escapa las fórmulas del CSV, guarda el backup en `backups/` con permisos
0600, y el texto sobre las sesiones abiertas se corrigió: no vencen solas en
15 minutos, se renuevan con cada pedido, así que después de aplicar hay que
esperar a que esas personas dejen de usar la app, volver a diagnosticar y
aplicar los `RESTO`.

Al desplegar, en cada entorno hay que correr la regularización
(`DESPLIEGUE_RENDER.md`): hasta entonces los accesos nuevos de la demo no
existen en esa base. Trabajador 0.44.01, Admin 0.47.01, Plataforma 0.43.01.

## Lo que el afiliado manda al sindicato es suyo (XSK H-0021, 2026-10-10)

`/api/reportar` y `/api/enviar-sindicato` guardaban el `Reporte` y el
`EnvioSindicato` con el CUIL que mandaba el navegador, y marcaban como
"enviado" cualquier recibo del sindicato cuyo id viniera en el pedido. Lo vio
el desarrollador de las puertas de alta durante el plan del módulo 11. Dos
consecuencias: un afiliado podía fabricar la prueba de afiliado cotizante
(art. 21 bis) a nombre de otro, y con un id ajeno (son consecutivos) podía
marcar el recibo de otra persona, que desde ese momento aparecía en Reportes
y en el Panel con nombre, CUIL y empresa sin haberlo consentido: dato
sensible por la Ley 25.326.

Ahora las dos rutas pasan por `_envio_del_afiliado`, que toma el CUIL de la
sesión firmada y corta con E-RECIBO-04 si el cuerpo trae otro (en el
resultado o en el recibo), y por `_recibo_propio`, que exige que el recibo sea
de la persona además del sindicato. Ante cualquiera de los dos no se escribe
nada. Tests en `test_envio_sindicato_idor.py`. Trabajador 0.44.02.

En el mismo bloque se arregló `test_panel_avisos.py`, que tenía el CI en rojo
desde el 2026-09-30: buscaba el título de Seccionales sin la clase
`titulo-pagina` que le sumó la regla de títulos del 2026-09-24.

## Reintegros entre los descuentos: la zona la dice dónde está impresa la línea, no el signo (2026-10-11)

SDN subió un recibo de AEFIP de febrero de 2015, bien leído, que la app dio
por mal. Entre los descuentos traía "IMP.GCIAS. PERIODOS ANTERIORES" en
**+62.949,21**: una devolución de Impuesto a las Ganancias. El resultado decía
"Total ingresos $107.924,61" (el impreso era 44.975,40), que la suma de
descuentos (-16.489,08) no coincidía con la impresa (46.460,13), y una
diferencia de $72,65 en jubilación y de $19,82 en PAMI y obra social.

**Causa.** El código 433-001 no estaba en el catálogo, y
`detectar_nuevos` decidía el tipo de un concepto nuevo **por el signo**:
positivo = haber. El afiliado vio el "¿Remunerativo?" con el Sí marcado de
fábrica, y el concepto quedó dado de alta como haber remunerativo (pendiente de
revisión, pero los pendientes participan igual del cálculo). De ahí el bruto
inflado, la base de los aportes inflada (no se notó porque el sueldo ya pasaba
el tope) y los dos totales que no cerraban. El total de descuentos de AEFIP es
la suma con signo de su columna: 62.949,21 - 16.489,08 = 46.460,13.

**La regla.** Un recibo tiene dos zonas, haberes y descuentos, y a cuál
pertenece una línea lo dice **dónde está impresa**. El signo solo dice si va
en el sentido de su zona o al revés:

- entre los descuentos y con el signo contrario al de los descuentos =
  **reintegro**: no es remuneración (no suma al bruto ni a la base de los
  aportes) y entra entero al neto;
- entre los haberes y en negativo (inasistencias, ajuste de otro mes) = haber
  que resta: baja el bruto y la base.

El "signo de los descuentos" es de cada recibo: unos los imprimen en negativo
y otros sin signo en su columna (ya se había visto en el banco de pruebas, con
"173.520,83" contra "-173.520,83"). Lo define la mayoría de los aportes de ley,
que son descuentos por definición.

**Cómo quedó.**

- `extractor.py` pide un dato nuevo por línea, `seccion`
  (`haberes` / `no_remunerativos` / `descuentos`): es ubicación, no cálculo, y
  con el recibo a la vista la IA lo ve sin dificultad. El banco de pruebas lo
  compara entre modelos.
- `validador.repartir_por_zona` es la ÚNICA implementación de la regla. La
  usan `validar` (zona por el catálogo; para un concepto **pendiente** manda la
  sección de la línea, porque ese tipo no lo eligió nadie), `totales_leidos`
  (los totales de la pantalla de confirmar, que antes sumaba el navegador por
  el signo) y `detectar_nuevos` (tipo por sección; el reintegro sale
  `reintegro: true` y nunca remunerativo; los no remunerativos, en No). Sin
  sección, el criterio viejo del signo.
- El total de descuentos impreso se compara sin signo y, con reintegros, vale
  tanto el bruto como el neto de reintegros. El neto se suma con el signo de
  cada zona, así que también cierra en los recibos con descuentos sin signo,
  que antes daban siempre "no coincide".
- `totales` suma `reintegros` y el resultado trae la lista, más una alerta
  `reintegro` que explica qué es y que no cambia los aportes. El reintegro de
  una cuota sindical resta de la retención. En las pantallas: fila
  "Reintegros" en los totales (afiliado, Reportes y modal del Panel), el chip
  del concepto nuevo dice "reintegro" y el "¿Remunerativo?" solo se pregunta
  para un haber.

**El tope de esa fecha.** Con la regla aplicada, el recibo seguía marcando
$72,65 de menos en jubilación. El recibo estaba bien: aplicaba $36.531,48, el
tope de la Res. ANSES 449/2014 (art. 7, vigente desde el devengado septiembre
2014). La semilla arrancaba en una vigencia "2015-01" de $37.191,95 marcada
por_verificar, que no existe (el tope cambia en marzo y septiembre). Se corrigió
el CSV y la migración `e28e33b0aec5` corrige las bases ya sembradas, solo si
la fila sigue como la dejó la semilla. Probada sobre Postgres en los tres
casos: fila de la semilla, vuelta atrás, y 2014-09 ya cargada a mano.

Tests: `test_reintegros.py` (el recibo con sus importes reales e identidad
sintética, el concepto pendiente cargado por el signo, un reintegro debajo del
tope, descuentos sin signo, la cuota sindical, el alta por sección y el tope).
Trabajador 0.44.03, Admin 0.47.02.

## Catálogo contra recibo: por qué no hay un rubro "reintegro" y qué pasa cuando el catálogo está mal (2026-10-11)

Después del arreglo de los reintegros, SDN planteó si la devolución de
Ganancias no debería tener un rubro propio, o pasar a "ingreso no
remunerativo". Se evaluó y se decidió que **no**, por tres motivos:

- **Hay dos "reintegros" distintos.** La devolución de algo retenido
  (Ganancias, aportes en exceso, cuota cobrada de más) es plata del propio
  trabajador que vuelve, va impresa entre los descuentos y el total de
  descuentos la neta. El reintegro de gastos o de guardería (arts. 103 bis y
  106 LCT) lo paga el empleador y va entre los haberes: ese sí es un ingreso
  no remunerativo, y el sistema ya lo trata así. Un rubro único los mezclaría.
- **"Ingreso no remunerativo" rompe tres cosas** si se usa para la
  devolución: el control de totales (el bruto daría 107.924 contra 44.975
  impreso y el total de descuentos deja de cerrar), el "bruto" del Panel
  Sindical (sale de ese total) y toda fórmula sobre `total_ingresos` (una
  cuota sindical sobre el total de haberes cobraría sobre la devolución).
- **Ser reintegro es del mes, no del concepto.** El 433-001 retiene un mes y
  devuelve otro; el 161-001 hace lo mismo en el ajuste anual. Además el tipo
  binario está en unas 40 líneas de 8 archivos: un tercer valor caería en
  silencio en la rama "descuento" de cada `if`.

Queda el modelo de dos ejes: el catálogo dice la zona (haber o descuento) y
el recibo dice el sentido de la línea dentro de su zona.

**Lo que se reforzó**, porque el catálogo le ganaba a la sección leída en
cuanto el concepto estaba revisado (alguien confirma la devolución como haber
y vuelve el error):

1. `validar` arbitra con los totales impresos. Si un concepto revisado está en
   un rubro y la IA lo leyó en el otro, se arma el reparto también "según el
   recibo" y se usa ese SOLO si con él cierran todos los totales que se pueden
   controlar y con el catálogo no. Si no hay totales o no cierran de ninguna
   forma, manda el catálogo. Cuando gana el recibo sale la alerta
   `concepto_mal_clasificado` ("…figura entre los descuentos de tu recibo,
   pero tu sindicato lo tiene cargado como haber…"). El control de totales se
   mudó a `validador.controlar_totales`, única implementación para los
   chequeos y para el arbitraje.
2. La pestaña Conceptos dice dónde leyó la IA cada código:
   `db.secciones_vistas` abre el JSON de los últimos 500 recibos del
   sindicato (con la sesión del request) y `validador.clasificacion_vista`
   propone el rubro por mayoría, sin proponer nada ante un empate. El
   pendiente muestra "Confirmar como descuento"; el revisado en el rubro
   contrario queda marcado, con un aviso arriba y el botón "Pasar a
   descuento" (`/admin/concepto/confirmar` acepta ahora `tipo` y
   `remunerativo`). Una ayuda fija explica cuándo una devolución va como
   descuento y cuándo un reintegro es un haber no remunerativo; Aprendizaje
   dice lo mismo.

Tests: `test_reintegros.py` (arbitraje: gana el recibo, sin totales manda el
catálogo, IA que ubica mal una línea, totales que no cierran) y
`test_rubro_visto.py` (conteos por código y empleador, aislamiento entre
sindicatos, la pantalla y el botón). Trabajador 0.44.04, Admin 0.48.01.

## Registro confirmado por mail, niveles de fiabilidad y recuperación de clave (2026-10-11)

Plan acordado con SDN decisión por decisión en `PLAN_REGISTRO.md` y
construido el mismo día por un equipo de agentes en olas (siete de
desarrollo, cinco de QA), con Code como coordinador: cada desarrollador en
un worktree propio contra un contrato de firmas fijado de antemano, QA
adversarial sobre cada bloque, y lo que el QA encontró se cerró antes del
merge. Cierra H-0017 (el alta acreditaba identidad solo con el CUIL, que es
público: el primero que llegaba se quedaba con la cuenta) y las decisiones
R2 (niveles de fiabilidad) y R3 (recuperación de clave) del relevamiento.

**Lo que se construyó.** `correo.py` (Resend por `avisos.colm3na.com.ar`,
un POST con urllib, sin librería, el patrón de `telegram.py`) y
`captcha.py` (Cloudflare Turnstile, falla cerrado, tope al largo del token);
freno por IP y captcha en los dos registros, con su propio código de error
para que la espera de un login no abra la pestaña "Registrarme"; la CSP
ensanchada con Cloudflare SOLO en `/ingresar*` (`RUTAS_CON_CAPTCHA`). El
modelo: `nivel_fiabilidad`/`nivel_origen`/`nivel_actualizado`,
`mail_padron`, `mail_declarado`/`mail_declarado_confirmado` y
`clave_temporal` en las dos cuentas, `Sindicato.acepta_mail_declarado`, la
tabla `CodigoVerificacion` (un código usado o vencido no se borra: es la
traza), migración `f2d3d0bcf179` con backfill (las cuentas existentes
quedan nivel 1 `cuil_padron`, y a 3 las que ya tienen un recibo propio). El
registro en tres pasos para trabajador y empresa (`/registro/iniciar`,
`/registro/mail`, `/registro`), con el estado entre pasos en un token firmado
(`auth.firmar_paso`/`leer_paso`, propósito y vencimiento propios: una sesión
no sirve como token de paso ni al revés). Nivel 3 automático, columna y
botones en Trabajadores y Empleadores, interruptor en la ficha del
sindicato, recuperación autoservicio (`/ingresar/recuperar`), clave
temporal desde el panel con cambio obligatorio en el primer ingreso, y la
tarjeta "Confirmá tu mail" para las cuentas viejas.

**Lo que el QA encontró, y cómo se decidió.**

- *El mail del padrón era el mail que la persona edita.* `CuentaTrabajador.mail`
  lo escribe el afiliado desde su perfil (regla vigente: la persona es dueña
  de sus datos), así que mandar ahí los códigos permitía a un impostor
  redirigírselos. Decisión: tres mails que no se mezclan. `mail` es contacto
  y no sirve para códigos; `mail_padron` lo escribe solo el sindicato (alta
  individual y masiva, que ahora también lo actualiza para un CUIL ya
  existente); `mail_declarado` lo da la persona y se confirma con código. En
  la edición desde el panel, `mail_padron` se escribe solo si el admin
  cambió el mail respecto del contacto actual: si reenviaba el formulario
  precargado, el contacto del impostor se volvía mail del padrón. Las
  cuentas ya registradas quedan con `mail_padron` vacío (procedencia
  desconocida: conservador); el sindicato lo recarga por alta masiva.
- *El nivel 3 se falsificaba con un POST.* `/api/validar` recibe el recibo
  del cliente (CLAUDE.md ya decía que "se puede llamar sola con cualquier
  payload"), así que un impostor subía a nivel 3 sin documento. Decisión: el
  nivel sube en `/api/leer`, después del corte de pertenencia, solo si el
  CUIL leído por la IA es el de la sesión. Es la letra de R2: "recibo propio
  verificado por la IA".
- *Un admin tomaba la cuenta de alguien de otro sindicato.* Cargaba el CUIL
  (público) en su padrón, le restablecía la clave y entraba. Decisión: un
  sindicato responde por una cuenta solo si la persona ya estaba en SU padrón
  cuando la creó (`Trabajador.registrado`, que el registro marca sobre los
  empadronamientos que existían en ese momento; `db.padron_responde_por`).
  Si no, no restablece, no confirma, no pisa nombre ni mail del padrón, y el
  panel muestra "—" sin botones. Condiciona en parte D6 (un gremio que carga
  a una persona ya registrada no puede restablecerle la clave: lo hace
  plataforma o la persona por el mail del padrón) a favor de no abrir una
  toma de cuentas entre sindicatos.
- *Los intentos del código no se persistían y dos intentos paralelos
  contaban uno.* `verificar_codigo` incrementaba `intentos` sin commit y el
  idioma de las rutas (`with get_session(): ... raise ErrorApp`) hace
  rollback: el tope de 5 no existía. Decisión: el helper hace commit él
  mismo (excepción con motivo a "ningún helper hace commit") y lee la fila
  con `FOR UPDATE`, así un código correcto se consume una sola vez. El hash
  del código pasó a HMAC con `SESSION_SECRET` (con la base filtrada, un
  SHA-256 pelado de 6 dígitos se rompe en segundos) y `crear_codigo` aplica
  el cupo por sí mismo, como defensa en profundidad.
- *El error `domicilio` enumeraba afiliados sin frenarse.* Se decidía
  después de consultar el padrón y no sumaba al freno. Ahora se valida antes
  del padrón y cuenta.
- *Un token propio salteaba el captcha del paso 3 y enumeraba el padrón.*
  Bastaba un token de paso válido (de cualquier CUIL) para no exigir captcha,
  y el número del token se comparaba después de mirar el padrón. Ahora se
  compara antes, y con el canal prendido el token válido es condición para
  consultar el padrón. El token del paso de mail lleva además el `tipo`
  (trabajador/empleador): sin eso cruzaba entre las dos apps para un número
  que fuera afiliado y empleador a la vez.
- *El canal de mail como arma.* El cupo era solo por CUIL: con N afiliados
  sin mail del padrón se mandaban 3×N códigos a un mismo mail ajeno, y con
  mil CUILes se agotaba el plan gratuito de Resend en una hora. Ahora hay
  también cupo por destino, y cada pedido de código suma al freno de la IP
  aunque salga bien (antes los exitosos eran gratis, y cada uno devolvía la
  pista del mail de otra persona).
- *Un token no ASCII daba 500.* `hmac.compare_digest` sobre `str` levanta
  `TypeError` con caracteres fuera de ASCII: cinco rutas públicas devolvían
  500 (y una alerta a Sentry y Telegram) con `token=é.é`. Se compara en
  bytes, también en `leer_sesion`.
- *Dos cosas quedan diferidas a BACKLOG con test `xfail`*: la sesión abierta
  sobrevive a un cambio de clave (hace falta una huella de la clave en el
  token y una consulta por request), y un tercero puede invalidar el código
  vivo de una persona pidiendo otro (tensión con "un solo código vivo").
- Menores: destino del mail validado antes de salir hacia Resend (con un
  mail declarado `a@b.com\r\nBcc:` no sale nada), `pista()` estricta, la
  pantalla de la clave temporal avisa que la clave es una sola para todos los
  sindicatos, el Admin de Seccional ve los botones solo en su alcance, y las
  cuatro acciones del panel quedan en el log con operador y CUIL (la tabla
  de bitácora del sindicato va al backlog).

**Riesgo residual, aceptado (H-0022).** El registro y la recuperación
responden distinto según el CUIL esté afiliado o tenga mail del padrón; con
la variante de mail declarado no hay forma de no decirlo, y la persona
necesita saber que tiene que ir al sindicato. Lo encarecen captcha y freno
(que se saltea rotando `X-Forwarded-For`, parcial a propósito como H-0008) y
lo cierra el perímetro de Cloudflare.

**Canal apagado = las demos siguen (D9).** Sin `RESEND_API_KEY` +
`MAIL_REMITENTE` el registro salta el código y la cuenta nace nivel 1
visible; sin `TURNSTILE_*` no hay captcha. `chequeo.py` lo reporta. Los
prerrequisitos (Cloudflare para `colm3na.com.ar`, Resend verificando
`avisos.colm3na.com.ar`, el sitio de Turnstile, las cuatro variables) están
en `DESPLIEGUE_RENDER.md`; hasta configurarlos en Pruebas, H-0017 queda en
corrección.

Tests: `test_canales_registro.py`, `test_registro_modelo.py`,
`test_auth_paso.py`, `test_registro_flujo.py`, `test_registro_panel.py`,
`test_recuperacion_clave.py`, más los cinco archivos `test_qa_*.py` que
dejaron los QA (sus hallazgos en rojo pasaron a verde con los arreglos; los
dos `xfail` documentan el límite del freno por IP). Trabajador 0.45.01,
Admin 0.49.01, Plataforma 0.43.03.


## Panel Sindical v2: el plan y el robot de paridad (2026-10-12)

**De dónde sale.** SDN preguntó si se podía usar React para mejorar la
estética y lo que la interfaz puede ofrecer, sin tocar la lógica ni arriesgar
lo que funciona, empezando de a poco. La respuesta fue sí para las pantallas
que ya hablan JSON con el servidor, y el Panel Sindical es la mejor candidata:
página propia, todos los datos desde `/admin/dashboard/*` y nada de negocio en
el cliente. Al comparar React con Preact pesó lo que el proyecto ya tiene como
regla: nada de CDN, todo vendoreado, el deploy de Render es `pip install` y
los tests leen el JS que corre. Preact + htm se usan sin build, como Chart.js
y Leaflet; React 19 ya no publica versiones para cargar directo en el
navegador. El plan (`PLAN_DASHBOARD_V2.md`) se acordó decisión por decisión;
SDN sumó animaciones fluidas en gráficos, KPIs y modales, para que el piloto
muestre una mejora visual además del cambio técnico.

**Las reglas del front que hay que portar.** El plan las lista en §3.1 porque
ninguna se ve y cada una costó un incidente: la fecha de hoy que manda el
servidor, la cola de 4 pedidos y el reintento ante un 503 (el cuelgue del
2026-09-18), el motivo del 422 a la vista, el saneo de la URL. La v2 tiene que
cumplirlas todas.

**El robot de paridad (bloque 0).** `e2e/paridad.py` + `e2e/test_paridad_dashboard.py`.
Abre la v1 con 7 combinaciones de filtros (las 6 del plan más una URL con
fecha futura, para el saneo) y arma una LECTURA de lo que el panel muestra:
KPIs, contadores, tabla, semáforo, burbujas del mapa, filtros activos, los
datos de cada gráfico leídos de Chart.js con `Chart.getChart` (son canvas, no
hay texto) y **los pedidos que hizo al servidor**, con los parámetros
ordenados. Ese último punto es la línea roja 3 del plan: si la v2 pide
exactamente lo mismo que la v1, el servidor le devuelve lo mismo. Los textos
se comparan por sus números, no por su formato, porque la v2 va a cambiar la
estética (D5). Corre con `prefers-reduced-motion` para que ninguna animación
deje un valor a medio camino.

Tres cosas que salieron al armarlo:
- **La cola de 4 se midió en un navegador de verdad**: contando pedidos en
  vuelo con los eventos de Playwright, la v1 llega a 4 y no pasa, en las 7
  combinaciones. Hasta ahora eso solo lo probaba `test_dashboard_cola_front.py`
  sobre el código.
- **El robot necesita su propia baranda**: `test_la_lectura_es_estable` lee la
  v1 dos veces con los mismos filtros y exige lo mismo. Si no, una diferencia
  con la v2 podría ser del robot y no de la v2.
- **El informe de los robots marcaba "FALLÓ" a los salteados**: un
  `pytest.skip` dentro del test (prerequisito que falta, o la v2 que todavía
  no existe) salía en rojo. Ahora sale como SALTEADO, con su motivo, y no
  cuenta para el total en verde.

Corrido en una sesión de Code en la nube: base nueva con la demo y el lote
UOM, uvicorn local y el Chromium preinstalado (`E2E_CHROMIUM_PATH`). 8 en
verde y los 7 de comparación salteados, como corresponde.

**El andamio (bloque 1, Admin 0.50.01).** `/admin/dashboard-v2` tiene las
mismas puertas que la v1 (sesión, módulo y permiso de la sección "dashboard")
y además responde 404 donde no hay distintivo de entorno, como `/entornos`
(D4). La página es una cáscara: encabezado común, mesa, los colores del
sindicato en `:root`, la fecha de hoy del servidor en `data-hoy` y un
`<div id="panel">` donde Preact monta todo.

Lo que tuvo vueltas fue la regla del sello `?v=` con módulos ES. Un
`import "./filtros.js"` sale sin sello y el navegador lo cachea una hora, así
que después de un deploy podría correr la página nueva con un módulo viejo:
la misma rotura que el modal de noticias del 2026-09-03. Por eso el código de
la v2 importa siempre por nombre (`"panel/filtros"`, `"preact"`) y la
plantilla recibe un `importmap` que arma `main._importmap_panel_v2()`
recorriendo `static/panel_v2/`, con el sello de cada archivo. `hooks.module.js`
de Preact importa `"preact"` por nombre, y el mismo mapa lo resuelve.
`test_dashboard_v2.py` busca todo `import` de la v2 y de lo vendoreado y exige
que esté en el mapa; probado al revés, un import por ruta lo hace fallar.

Otras tres cosas:
- **Lo vendoreado es byte a byte lo de npm**: `ORIGEN.md` guarda versión,
  integridad del paquete y SHA-256 de cada archivo, y el test los compara. Al
  vendorear apareció que htm es Apache-2.0 y no MIT, como decía el plan; se
  corrigió ahí y su licencia va como `LICENSE-htm`. pip-audit no mira
  JavaScript: quedó anotado en XSK (`avance.md`) que los vendoreados no tienen
  auditoría automática de CVE.
- **`mapa_funcional.py` no puede leer un importmap**: la plantilla lo recibe
  ya armado. Regla nueva: un `<script type="module">` trae todos los `.js` de
  su carpeta.
- **El enlace de la v1 a la v2 (D6)** es la única línea que se le agregó a la
  v1, y solo se dibuja con distintivo. Lleva los filtros que haya en la
  dirección al momento del clic: un `onclick` en línea, para no tocar
  `dashboard.js`.

Verificado en un navegador de verdad: `test_la_v2_abre_sin_errores` abre la
v2, controla que no haya errores en la consola ni archivos de `/static/`
rechazados, que se pinte la fecha del servidor, y que los dos enlaces lleven
de una versión a la otra con los filtros.

**El núcleo sin pantalla (bloque 2, Admin 0.50.02).** `estado.js` tiene el
estado de los filtros y la única función que lo cambia (D8); `api.js`, los
pedidos al servidor. Ninguno toca el DOM ni importa nada, así que Node los
corre de verdad.

La pregunta de este bloque era cómo saber que la v2 le pide al servidor lo
mismo que la v1, sin confiar en haber leído bien `dashboard.js`. La respuesta
fue no compararla contra la lectura sino contra la v1 misma:
`test_dashboard_v2_nucleo.py` extrae de `dashboard.js` las funciones que arman
y sanean el estado (`paramsDeEstado`, `estadoDeParams`, `setPreset`,
`reiniciar`, `alternarSeccional`, `aplicarEstado` y el encaje del salario de
`initCatalogo`) y las corre al lado de las de la v2. Con 8.000 direcciones al
azar (fechas que no existen, futuras o invertidas, ids rotos, salarios que no
son número, pestañas que no están) y 3.600 cambios encadenados, las dos tienen
que dar exactamente los mismos parámetros. Para confirmar que el test detecta
una diferencia, se cambió a propósito una regla en la v2 y falló mostrando las
direcciones exactas.

Lo que salió de comparar así son las rarezas de la v1, que la v2 copia para
pedir lo mismo: un día que no existe se corre (2026-02-30 es el 2 de marzo),
un `sal_min` que no es número cuenta como puesto, y **sin `sal_min` se
descarta el `sal_max` de la dirección**. Esa última es un bug de la v1: un
enlace con solo "hasta $2.000.000" abre sin ese filtro. Quedó en BACKLOG.md
para arreglarlo en las dos a la vez (D10), y el test lo va a exigir.

`api.js` es la `pedir` y la `enCola` de la v1 con lo de afuera inyectado
(fetch, la espera, qué hacer al perder la sesión). Una diferencia buscada: si
la ronda ya se abortó, la espera del reintento ni empieza.

**El mockup y la dirección B.** Antes del bloque 3, `disenos/panel-v2-propuestas.html`
(fuera de git; fuentes en `disenos/panel-v2/`) mostró tres direcciones con los
números reales de la demo + lote UOM, pedidos a los mismos endpoints del
panel, y las animaciones de D5 hechas con el mismo Chart.js de la app, para
no prometer nada que después no se pudiera hacer. A "Continuidad" mantenía el
orden de hoy; B "Sala de mando" ponía los números grandes sobre la tarjeta
oscura del vocabulario "Hilo" y los filtros en una barra; C "Por tema"
llevaba los filtros a un riel lateral y ordenaba el tablero por recibos,
trámites y comunicación. SDN eligió B.

**Filtros e indicadores (bloque 3, Admin 0.51.01).** La barra de la tarjeta
tiene el período rápido, los filtros puestos como pastillas que se sacan de a
una y Reiniciar; el resto va en un cajón que entra de costado (desde abajo en
el teléfono): el calendario pintable, formato, seccionales, empresas, el
salario de dos manijas y el buscador de afiliado. Cada control se comporta
como su par de la v1 y todos cambian el estado por el reductor (D8).

Lo que costó: el cajón quedaba debajo del encabezado aunque tuviera z-index
900. `<main class="mesa-cont">` se levanta sobre el fondo de la mesa con
z-index 1, y eso arma una capa propia: nada de adentro puede tapar lo que
está afuera. La v1 tiene su modal después de `</main>` por lo mismo. La v2
pinta lo que se abre por encima de todo en `#capas`, afuera de `<main>`, con
un "portal" de diez líneas (`panel/capa`). Otro detalle: el robot no puede
usar `wait_for_function` en estas pantallas, porque la CSP no deja evaluar
texto como JavaScript (no hay 'unsafe-eval', y está bien que no haya).

Cómo se verificó, sin mirar el código de la v1 sino la v1 andando:
- Un lector parcial de la v2 en el robot (`cubre`: indicadores y filtros) y
  `test_lo_que_ya_tiene_la_v2_coincide`: las 7 combinaciones dan los mismos
  indicadores, las mismas pastillas y la misma dirección que la v1, y la v2 no
  le pide al servidor nada que la v1 no pida.
- `test_los_controles_de_la_v2_dan_lo_mismo_que_la_v1`: el robot maneja la
  v2 como una persona (período, una seccional desde el cajón, formato, quitar
  una pastilla, Reiniciar) y en cada paso abre la v1 con la misma dirección.
  Las cinco veces, lo mismo.
- En Node, el atajo de período contra el `presetActivo` de la v1 con las
  mismas miles de direcciones, y los textos de las pastillas contra los de
  `pintarChips`.


**Gráficos, mapa y explorador (bloques 4 y 5).** Los siete paneles, el
semáforo, el mapa de seccionales, el explorador con sus pestañas y "Ver más",
y el modal "Ver" con sus cuatro fichas (recibo, trámite, consulta,
notificaciones del día). Cada gráfico es Chart.js detrás de un `useGrafico`
que lo crea la primera vez y después le cambia los datos y llama a
`update()`: así anima del valor viejo al nuevo en vez de volver a dibujarse
desde cero (D5). El clic en un gráfico despacha una LISTA de acciones al
reductor (filtrar y cambiar de pestaña en un solo paso), y una pestaña nueva
con los mismos filtros trae solo el explorador, como la v1. El mapa usa la
misma `MapaMT` de la v1; el globo de cada burbuja se arma con Preact sobre
un nodo propio, sin `innerHTML`.

**El Asistente y la voz (bloque 6).** El cajón de la v1 con el mismo
recorrido: la foto del estado que viaja con cada pregunta, el historial de
cuatro intercambios en memoria, "Volver", los homónimos elegidos con un clic
sin volver al modelo, el micrófono con envío solo a los cuatro segundos, y la
barra chica del teléfono. La foto del estado (`estadoPlano`) y su vuelta a
parámetros (`comoParams`) pasaron a `estado.js`, y el test de Node las
compara contra el `estadoPlano` de la v1 en los mismos 3.600 cambios
encadenados. Lo nuevo es la entrada de cada burbuja y una salida más suave
del cajón; con "reducir movimiento", quieto. De paso, en el teléfono las
pastillas de filtros puestos bajan a su propio renglón: entre "Más filtros" y
"Reiniciar" no tenían lugar y una se partía en tres líneas.

Cómo se probó sin gastar créditos: `test_el_asistente_de_la_v2_hace_lo_mismo_que_el_de_la_v1`
intercepta en el navegador el POST a `/admin/dashboard/asistente` y contesta
cuatro respuestas armadas con datos reales del sindicato (una que filtra, una
que no toca el panel, homónimos y un 429). Las dos versiones reciben las
mismas preguntas y tienen que mandarle al servidor exactamente lo mismo
(pregunta, foto y historial), decir lo mismo en el hilo y dejar la misma
dirección al filtrar, al elegir el homónimo y al volver. Para que el botón
exista hace falta una `ANTHROPIC_API_KEY`, pero alcanza con una falsa: el
modelo nunca se llama.

**Paridad y medición (bloque 7).** Con la v2 completa, `test_paridad_v1_v2`
dejó de saltearse: las 7 combinaciones del robot dan los mismos indicadores,
gráficos, semáforo, mapa, explorador y contadores, y los mismos pedidos al
servidor, nunca más de 4 en vuelo. Los robots de controles, de gráficos y del
Asistente manejan la v2 como una persona y, en cada paso, la v1 abierta con
la misma dirección muestra lo mismo. Uno de ellos fallaba una vez de cada
tres: apretaba Escape un cuadro antes de que el modal empezara a escuchar la
tecla. Ahora espera el foco en la X, que se pone en el mismo paso.

La medición de D9 (tiempo hasta ver los indicadores y peso), con la base de
la demo + lote UOM y 90 días de filtro:
- **Tiempo**: medido primero con uvicorn, la v2 salía 0,26 s más lenta con
  150 ms de latencia simulada. No era la v2 sino el banco: uvicorn sirve
  HTTP/1.1, el navegador abre 6 conexiones y la v2 pide 18 archivos de JS
  contra 5. Render sirve HTTP/2 (todo en paralelo por una conexión), así que
  se volvió a medir con hypercorn en HTTP/2: **1,73 s la v1 y 1,74 s la v2**,
  con los mismos 13 pedidos de datos. Antes se sumó `<link rel="modulepreload">`
  para cada módulo del importmap (y el importmap pasó al `<head>`): sin eso el
  navegador los descubre en cascada, un viaje al servidor por escalón.
- **Peso**: la v2 es **más pesada**. El JS que viaja comprimido es ~165 KB
  contra ~143 KB (+22 KB, +15%); la diferencia es Preact (~7 KB) y que los
  módulos de la v2 van con sus comentarios y sin minificar (no hay build, D1).
  Los estilos van en un archivo aparte que el navegador cachea (21 KB contra
  11 KB de `marca.css`), mientras la v1 los trae dentro del HTML en cada
  visita (45 KB sin comprimir contra 5 KB de la v2).

La cuarta condición de D9 dice "no es más pesada": por peso de JS no se
cumple. Queda para SDN junto con su uso en Pruebas.

**Movimiento, caso cero (2026-10-12, Admin 0.53.01).** SDN probó la v2,
pidió conservar las dos versiones para comparar mientras se mejora la nueva, y
marcó que las animaciones de los gráficos y la apertura de los modales eran
tan rápidas que casi no se veían. Lo planteó como el caso cero para mejorar de
a poco la interfaz de toda la plataforma.

El diagnóstico no fue la duración. Los gráficos se animaban **cuando llegaban
los datos**, y en un monitor se ven 2 o 3 de los 9 paneles al abrir: el resto
terminaba su entrada fuera de pantalla. Además la curva (easeOutQuart en 600
ms) hace casi todo el recorrido en el primer cuarto, así que se percibía como
150 ms. Y el modal abría recién cuando llegaba el detalle: primero una espera
sin nada y después una caja que aparecía casi de golpe.

Antes de construir se instaló la skill `emil-design-eng` de Emil Kowalski
(`.claude/skills/emil-design-eng/`, copia textual fijada a un commit, leída
entera, licencia MIT; `ORIGEN.md` dice de dónde sale y que ante un choque
manda `diseno-mi-trabajo`). Una regla suya cambió lo propuesto: el modal no
crece desde la fila tocada, porque eso es para popovers; los modales escalan
desde su centro.

Lo que se hizo:
- **Tokens de movimiento** (`--mov-*`, `--ease-*`) en `panel_v2/panel.css`.
  `panel/movimiento` los lee para Chart.js: CSS y gráficos usan los mismos
  números. Las reglas quedaron en `diseno-mi-trabajo` → "Movimiento".
- **Entradas al hacer scroll.** Un solo IntersectionObserver para todos los
  paneles (`alEntrar`), con escalón entre los que entran juntos. El gráfico se
  crea igual apenas llegan los datos, quieto y con el panel invisible (así el
  robot de paridad lo sigue leyendo), y al entrar en pantalla vuelve a cero y
  se dibuja (`reset()` + `update()`). La dona no giraba: `reset()` leía las
  opciones viejas, que todavía decían "sin animación". Se arregló aplicando
  primero las opciones de la entrada con `update("none")`.
- **El modal "Ver"** abre en el momento del clic con un esqueleto. Va arriba
  y no al medio de la pantalla, para que al llegar el detalle crezca hacia
  abajo sin saltar. El fondo se desenfoca apenas y el contenido llega nítido
  desde un desenfoque leve. Abre en 420 ms y cierra en 260.
- **Hover solo con mouse**, y solo levanta los gráficos, que se tocan. Los
  indicadores se aclaran. Todo botón se achica a .97 al apretarlo; la regla va
  con `:where()`, que no pesa, así cada botón conserva su propia transición.
- **El explorador**: la marca de la pestaña es una pastilla aparte que se
  desliza, las filas de "Ver más" entran escalonadas y un cambio de filtros
  renueva la tabla con un fundido corto.
- **Esqueletos con brillo** en los paneles y los indicadores mientras llegan
  los primeros datos.
- **Tooltips de la casa**: base oscura del sindicato, cifra en monoespaciada,
  sin muestra de color en los gráficos de una sola serie. La manito aparece
  sobre lo que filtra.

Los 31 robots de siempre siguen en verde, pero corren con "reducir
movimiento" y no prueban nada de esto. Por eso se sumó
`test_la_v2_con_movimiento`, el único que corre con el movimiento prendido.
Verifica que un panel de abajo espere a verse con sus datos ya cargados, que
el gráfico se dibuje al entrar, que el modal abra con el esqueleto antes de
que llegue el detalle (el detalle se retiene en el robot), que la marca quede
debajo de la pestaña elegida y que las filas nuevas entren escalonadas. Se
revisaron además cuadros a lo largo de cada animación, en escritorio y
teléfono.

**Movimiento, segunda vuelta (2026-10-13, Admin 0.53.02).** SDN probó en
Pruebas: los gráficos le seguían pareciendo muy rápidos y los modales
aparecían "sin ningún efecto, rápido y brusco". En los cuadros de la primera
vuelta el modal sí se animaba. La diferencia estaba en cómo se medía: en vez
de sacar fotos sueltas, se tomó en el navegador, cuadro por cuadro, qué
porcentaje de cada animación ya había pasado. Salieron dos causas:

- **Con el movimiento normal**, el modal estaba al 79% de opacidad a los 100
  ms y al 95% a los 150. Duraba 420 ms en el papel, pero la curva de salida
  fuerte (la que recomienda `emil-design-eng` para la interfaz de todos los
  días) hace casi todo al principio, y la escala de .96 apenas se notaba. Los
  gráficos crecían visiblemente durante unos 600 ms.
- **Con "reducir movimiento" prendido en el sistema** no había ningún efecto:
  marca.css corta todo con `!important`. El celular de SDN ya lo tenía
  prendido (por eso la colmena del Asistente se mueve igual desde el
  2026-09-05), y en una PC con Windows lo prende "Efectos de animación"
  apagado.

Lo que se hizo:
- **Duraciones de presentación** en los tokens: gráficos 1,4 s, con las barras
  en cascada (hasta 900 ms entre la primera y la última) y la línea que se
  dibuja de punta a punta; modal 650 ms; paneles 900 ms con 36 px de
  recorrido; indicadores 1,6 s. Y una curva nueva, `--ease-entrada`
  (easeOutCubic), para lo que tiene que verse entrar. Medido después: el
  modal llega al 52% a los 100 ms y sigue moviéndose hasta los 400; una barra
  crece durante más de un segundo.
- **El modal entra desde más lejos**: escala .92, 28 px más abajo y
  desenfocado, y llega nítido.
- **Con "reducir movimiento" quedan fundidos suaves** (200 a 500 ms) en
  paneles, modal, cajón y Asistente, sin nada que se desplace. Es lo que pide
  la skill de Emil ("menos y más suave, no nada"). Y un aviso arriba del
  panel dice que el sistema lo tiene prendido y cómo apagarlo en Windows,
  iPhone, Mac y Android.

Las reglas quedaron en `diseno-mi-trabajo` → "Movimiento", incluida una
nueva: medir el porcentaje que ya pasó a los 100, 200 y 300 ms antes de
opinar sobre una animación. La duración escrita no dice cómo se ve.

**Movimiento, tercera vuelta (2026-10-13, Admin 0.53.03).** SDN vio mejor los
gráficos, pero el modal todavía aparecía "como un rayo, ya completo", después
de "una pantalla gris translúcida por una fracción de segundo"; lo mismo le
pasaba a los gráficos al esperar datos. Además, en el explorador no encontraba
diferencias con la v1. Eran tres cosas distintas:
- **El modal** abría con un esqueleto gris, desenfocado y casi transparente.
  Cuando llegaba el detalle, la caja saltaba a su alto. Ahora se arma con lo
  que la fila ya sabe (`previa`: título, fecha, empresa...), pieza por pieza.
  Lo que llega del servidor se suma debajo, también en cascada, y la caja
  crece de a poco: un ResizeObserver mide el contenido y anima el alto. Las
  fichas llevan `key` en cada pieza, así lo que llega después se inserta en
  su lugar sin pisar lo que ya estaba. La caja se vuelve opaca en 220 ms.
- **Los paneles**, al cambiar un filtro, se ponían translúcidos (`opacity:
  .55`) hasta tener datos. Ahora quedan nítidos y corre una línea fina
  arriba. En la primera carga, en vez de barras grises, trazan las líneas de
  la grilla del gráfico (o los renglones de una lista) una por una.
- **El explorador**: sus cambios (la marca que se desliza, "Ver más"
  escalonado) eran demasiado sutiles. Ahora arma sus filas en cascada cada
  vez que la tabla se renueva, marca la fila bajo el mouse con un filo y
  enciende su "Ver", y los totales de las pestañas corren hasta su número.

**El movimiento, a todos los modales (2026-10-13; Trabajador 0.45.02, Admin
0.53.04, Plataforma 0.43.05).** SDN aprobó la tercera vuelta y pidió llevarla
"al modal de perfil, noticias, trámites, recibo y los que falten, sin afectar
funcionalidad". Relevados, son 25 modales en 9 pantallas, de seis familias de
caja (`.modal-hoja`, `.modal-notif-caja`, `.modal-articulo`, `.modal-recibo`,
`.overlay-ayuda-caja` y las imágenes ampliadas), y TODOS se abren y se cierran
igual: la clase `abierto` en el fondo, que pasa de `display:none` a `flex`.
Eso decidió el diseño, para no tocar ninguna de las ~40 funciones de abrir y
cerrar:
- **Las duraciones se mudaron a `static/movimiento.css`** (de `panel.css`, que
  ahora la carga antes). Ahí van también las reglas de los modales.
- **Entrar es CSS**: una animación arranca sola cuando el elemento aparece;
  una transición desde `display:none`, no. La caja centrada llega desde .94 y
  26 px más abajo, opaca en 220 ms; la hoja pegada abajo (perfil, "Acerca
  de", notificaciones) sube desde el borde con `--ease-hoja`. El fondo anima
  su color, no su opacidad, para no llevarse la caja con él.
- **Irse lo sostiene `modales.js`**: al ver que el fondo perdió `abierto`, le
  pone `mov-sale` el tiempo de la salida (320 ms) y después lo saca. El
  arrastre espera a que termine para devolver la caja a su lugar (si no, se
  la vería saltar al centro mientras se va), y si el modal se vuelve a abrir
  a mitad de la salida, vuelve a su lugar en el acto.
- **El contenido se arma**: los bloques del cuerpo (o los del contenedor que
  cada pantalla llena con innerHTML) entran en cascada, de a 45 ms. Lo que
  dice exactamente "Cargando…" -- hay once lugares que lo escriben -- se marca
  `mov-cargando` y se dibuja como tres líneas que respiran (un título, el
  título mismo respira); en la noticia y el beneficio, que dejan el cuerpo
  vacío mientras esperan, las líneas van en el cuerpo. Cuando llega el
  detalle, se arma de nuevo y la caja crece de su alto viejo al nuevo, todo
  antes de que el navegador pinte (los MutationObserver corren antes), así
  que el salto nunca se ve. Un repintado cualquiera, como un mensaje nuevo en
  el chat de un trámite, solo ajusta el alto: rearmar todo cada vez sería
  ruido.
- **Afuera, a propósito**: el "Ver" del Panel (`.overlay-det`). La v1 recibe
  solo arreglos mientras SDN decide D9 y la v2 trae su propio movimiento.
- **Medido cuadro por cuadro** dentro de la página (requestAnimationFrame),
  con la red frenada por CDP y el service worker bloqueado: con el worker
  activo los pedidos de la página no pasan por el freno y "llegaban" en el
  primer cuadro.

Un error que estaba de antes y apareció al mirarlo: **cinco modales de
`/admin` (trámite, trámite de empresa, seccional, avisar y publicar encuesta)
quedaban DEBAJO de la barra fija de pestañas.** Viven adentro de
`.mesa-cont`, que desde la "mesa" (2026-09-24) arma su propia capa con
`z-index: 1`, y el 250 del modal solo valía adentro de ella. En un trámite
largo la caja, centrada, metía su encabezado detrás de la barra: no se veían
ni el número de expediente ni la X de cerrar. Arreglo en `interior.css`:
mientras hay un modal abierto adentro, la capa sube a 45 (arriba de la barra,
21, y de los botones flotantes, 40), pero no a más: el detalle de un mensaje
vive afuera (250) y se abre ENCIMA del trámite, y tiene que seguir arriba.

El robot del arrastre (`e2e/test_robot_modales.py`) medía la caja apenas
visible, a mitad de su entrada: ahora espera a que termine de llegar
(`_quieto`, que ignora las animaciones infinitas) y prueba además reabrir el
perfil mientras se está cerrando.

**Y las vistas de Trámites (2026-10-13, Trabajador 0.45.03).** SDN lo probó en
Pruebas: "se ve bien; los trámites del trabajador no tienen el efecto". No lo
tenían porque no son modales: la pestaña Trámites del afiliado (y su espejo en
la app de empresa) cambia de VISTA adentro de la pestaña -- lista, formularios,
formulario, detalle --, con `style.display`, y espera con la ruedita de
`.cargando`. La marca `data-mov-vista` (en la pestaña y sus cuatro vistas) les
da el mismo tratamiento desde `modales.js`: al aparecer, sus piezas entran en
cascada; la ruedita se esconde y quedan las líneas que respiran (el detalle
muestra ya el número de expediente, que es lo que se sabe); y cuando llega la
respuesta se arma LO QUE LLEGÓ (los nodos nuevos, sin repetir los que vienen
adentro de otro y en orden de lectura), no la vista entera. Lo que no hacen es
crecer de a poco: una vista está en el flujo de la página y animar su alto
reacomodaría todo lo de abajo cuadro por cuadro. Cambiar un filtro de la
lista, que repinta sin esperar, no rearma: sería ruido.

**Y todas las pestañas de las cuatro apps (2026-10-13; Trabajador 0.45.04,
Admin 0.53.05, Plataforma 0.43.06).** Con "seguí", lo que faltaba de la misma
familia: las 7 pestañas del afiliado (y el historial de recibos), las de la
empresa, las 14 del panel del sindicato con sus sub-pestañas y las 9 de
plataforma con las de Uso de IA llevan `data-mov-vista`; plataforma empezó a
cargar `modales.js` y `movimiento.css`. Tres ajustes que salieron al medirlo:
- **Una pieza más alta que dos pantallas no se anima entera.** En la pestaña
  Trámites del panel (2000 filas), subir la tabla a su propia capa para
  fundirla y moverla le sumaba 100 a 200 ms al cambio de pestaña (medido
  contra la misma página sin `modales.js`: 337 contra 237 ms). Ahora se entra
  en ella y se arma lo que se ve; si es una sola cosa enorme, queda quieta.
  Con eso, el cambio cuesta lo mismo que sin el efecto.
- **Lo que llega se arma hasta 40 piezas**, en orden de lectura y sin
  comparar cada una contra todas (eso era cuadrático con 2000 filas).
- **Un panel que se repinta en cada tecla** (la vista previa de Noticias)
  no se recorre entero: solo se mira si había una espera o si lo que llegó
  trae una. Y la ruedita que viene con un texto ("Leyendo tu comprobante…")
  se queda como está: explica qué pasa. "Cargando…" en la celda única de una
  tabla sigue siendo celda.

## La Bancaria con la grilla de agosto 2026: básico no es conformado (2026-10-13)

Al relevar la web oficial de La Bancaria se leyó la grilla firmada de agosto
2026 (`GRILLAS-AGOSTO-2026.pdf`, 8 páginas escaneadas, transcriptas a mano a
`docs/cct-1875-bancarios.md`) y el modelo de `cargar_bancaria.py` estaba mal
en tres cosas:

1. **Tomaba el conformado como básico.** `SUELDO_INICIAL = 2.463.757,68` era
   el "Salario Inicial" del comunicado de julio, que es el **conformado**: la
   remuneración mínima garantizada hasta los 15 años de antigüedad. El básico
   del inicial es $ 1.642.764,63. Ahora el recibo lleva el básico de la
   grilla y una línea "Complemento salario conformado" por la diferencia. El
   nombre y la mecánica (piso del básico, sin contar los adicionales de
   función) son un supuesto: la grilla no dice cómo lo imprime un banco y no
   se encontró fuente. SDN decidió dejarlo así hasta saberlo.
2. **Los adicionales como % del inicial de 1975.** Hoy la grilla publica
   montos fijos (cajero $ 163.963,06, falla $ 287.355,05, títulos, zona
   patagónica en tres tramos). Computación, técnicos, máquinas, portavalores
   y nocturno no tienen monto vigente y se dejaron de simular.
3. **El ROE como un solo monto.** Sale de una tabla de 4 tramos de bruto × 6
   tramos de ROE del banco, anual, de a 1/12; cada banco del lote tiene su
   tramo fijo y uno no paga. Verificado: el inicial en el tramo 3,5–8,75% da
   los $ 72.413,50 del comunicado.

Los coeficientes de la rama administrativa resultaron ser los mismos del
art. 5 de 1975 (lo distinto son maestranza y ordenanza, que el lote no usa).
La grilla pasó a un módulo puro, `grilla_bancaria.py`, para que el lote, el
generador de PDF y el test lean los mismos números.

**Regenerar sin re-sembrar.** `lote.sembrar_base` es idempotente para las
filas pero vuelve a sortear el nombre de cada afiliado y lo escribe en su
cuenta: llamarlo para regenerar recibos le cambiaba el nombre a los cien.
`--rehacer-recibos` arma la lista de trabajadores desde la base. Por la misma
razón la antigüedad del agente pasó a derivarse del CUIL (`antiguedad_de`):
el valor sorteado por el lote no quedaba en ninguna columna.

**Diez PDF de prueba** (`docs/recibos-bancaria-prueba/`), del CUIL de prueba
de Pruebas, siete bien y tres con error. Un caso previsto se cayó al
verificarlo: una cuota sindical al 2,5% no es un error para la app, porque el
tope del 2% (art. 133) solo mira las cuotas de **convenio** y la de La
Bancaria está cargada como **afiliación**; se cambió por un neto mal sumado.
El test arma cada caso como el PDF y lo pasa por el camino de `/api/leer` +
`/api/validar` (alta de los códigos nuevos como pendientes, aportes
vinculados a su genérico): sin ese paso, con códigos que el catálogo no
conoce, todo da diferencia.


## Herramientas en /entornos y la Calculadora bancaria (2026-10-13)

SDN pidió retomar una calculadora de sueldos bancarios que había quedado a
medio hacer en otro chat (no llegó al repo: ni rama ni commit), ahora con la
grilla de agosto 2026 ya transcripta, como **asistente de la implementación**.
No va en las apps de sindicato ni de trabajador: se abrió una pestaña
**Herramientas** en `/entornos` para este tipo de desarrollos. Las decisiones,
tomadas con SDN una por una antes de construir:

- Arma el **recibo esperado** y, con un botón opcional, **chequea un recibo
  real** cargado **a mano** renglón por renglón (sin IA ni costo), con los
  totales impresos y renglones que la calculadora no tiene.
- **Las tres ramas completas**, por antigüedad y por jerarquía.
- **Varias grillas con mes**: la de agosto pasó de constantes en
  `grilla_bancaria.py` a `data/grillas_bancarias/2026-08.json`, armado desde
  las tablas de `docs/cct-1875-bancarios.md` (no se volvió a tipear ningún
  número) y controlado con la regla de que todo básico sobre el piso es
  coeficiente × la misma unidad (≈ $ 1.474.068): las tres ramas cierran.
  Las constantes que usan el lote y los PDF siguen existiendo, derivadas de
  la grilla más nueva, y el lote da lo mismo que antes.
- Suma falla de caja en moneda extranjera, guardería, conectividad, Día del
  Bancario y cuota (afiliado sí/no, % editable). **Ganancias no se calcula**
  (deducciones, cargas de familia y acumulado anual la harían más grande que
  todo lo demás): renglón a mano.
- **Casos guardados** con nota libre, para revisarlos y corregir la
  calculadora o el auditor de recibos: lista con estado (nuevo / revisado /
  aplicado / descartado) y CSV. Sin nombre ni CUIL.
- Solo local y Pruebas, con la puerta de `/entornos`.

Probado con un robot de Playwright contra la app local (calcular, cambiar de
rama, chequear, renglón extra, guardar, revisar, cambiar estado, reabrir el
caso en la calculadora, la pestaña de la landing y el ancho de un teléfono).
Dos detalles que salieron de ahí: la nota de la categoría ("coef. 1,00") y un
fondo con `background-attachment: fixed` que no pintaba la página entera.

**Primera vuelta de SDN** (mismo día, Plataforma 0.45.01): en la pestaña
Herramientas ya no aparecen los Recursos debajo; la calculadora dice qué no
contempla (Ganancias, retroactivos y ajustes de otros meses); y "Chequear
recibo" suma la lectura con IA. La carga a mano había quedado como única vía
porque en la pregunta de diseño se anotó esa opción; SDN esperaba las dos.
La lectura reusa el extractor y el enmascarado de `/api/leer`, ubica cada
línea por su texto (cada banco numera a su manera), manda lo desconocido y
los reintegros a la vista, elige la categoría por el básico leído y avisa en
rojo si el entorno tiene el extractor simulado (`MOCK_EXTRACTOR`).


### El enmascarado tapaba "Sueldo" en "Sueldo básico" (2026-10-13)

SDN leyó con IA el recibo simulado 02 en la Calculadora bancaria: el bruto
cerraba pero el básico no aparecía, la categoría quedaba en la primera y el
complemento esperado salía en $ 862.296,61 (conformado menos el básico del
piso) contra los $ 686.978,98 del recibo.

La causa estaba en el enmascarado y no en la calculadora. Al pie del recibo
dice "Acreditado en cuenta sueldo BANCO DE PRUEBAS DEL LITORAL S.A.": una
frase sin números que lleva una forma jurídica se toma entera como razón
social (paso 4 de `enmascarado.analizar`), y el paso 5 aprende esa razón y
busca sus pedazos de 6+ letras en todo el documento. "sueldo" es uno, así
que se tapaba en "Sueldo básico" y la IA perdía el renglón. Afecta igual a
`/api/leer`: esa frase es muy común en los recibos bancarios reales.

Arreglo: lo aprendido de la razón social no se busca adentro de la tabla de
conceptos (`_en_tabla`). La razón social ahí no aporta identidad y tapar un
concepto va contra la regla del enmascarado (nunca estorba al análisis).
Test: `test_preparacion.py::test_lo_aprendido_de_la_razon_social_no_se_tapa_en_la_tabla`,
con el PDF 02. Además la calculadora avisa cuando no se leyó el básico, en
vez de quedarse callada con la primera categoría. Trabajador 0.45.05,
Plataforma 0.45.02.

### Calculadora bancaria, segunda vuelta de SDN (2026-10-13)

Con el recibo 02 leído bien (después del arreglo del enmascarado), SDN pidió:

- **El análisis con IA en su propio recuadro**, que se abre con "Analizar con
  IA" (al lado de "Chequear recibo") y muestra la misma espera que el
  análisis de recibo del afiliado: aro con el reloj y las fases (abrir,
  tapar datos personales, leer con IA, ubicar cada renglón). "Del recibo
  real" pasó también a un recuadro aparte.
- **La categoría no se cambia sola.** Antes la lectura la elegía por el
  básico sin preguntar. Ahora se propone, debajo del selector de categoría y
  en el recuadro de la IA, con un botón "Ajustar al recibo" por cada
  categoría que tiene ese básico (las tres ramas pueden compartirlo). Vale
  igual si el básico se carga a mano.
- **Colores de la diferencia**: rojo si pasa el 1% de lo esperado, amarillo
  hasta el 1% (`grilla_bancaria.gravedad`). Es solo el color: la tolerancia
  de $ 1 y el resumen ("n de m no coinciden") no cambian. Como el amarillo
  quedó para eso, los totales pasaron al celeste de los gráficos de
  `/entornos` (#8ecbff).

De paso, al probarlo con un robot apareció que la IA ubicaba 10 renglones y
la tabla mostraba 7: función cajero, falla de caja y título se perdían en
silencio porque la calculadora no los tenía elegidos. Ahora salen en su
sección con esperado "—", diferencia en rojo y qué tildar
(`FUERA_DEL_ESPERADO`); cuando se tilda, pasan a ser renglones comunes.
Plataforma 0.45.03.

### Otros del recibo: lo que no es de convenio, a la par (2026-10-13)

SDN: un recibo puede traer conceptos de ingreso o de egreso que la
calculadora no tiene, y alguno puede ser una condición especial; si no se
muestran se pierden. Hasta acá iban a "Renglones que la calculadora no
tiene", fuera de la tabla, y no sumaban a nada: el bruto y el neto daban
diferencia sin decir de dónde, y si eran remunerativos también la
jubilación, el INSSJP, la obra social y la cuota.

Ahora van a una columna propia, **"Otros del recibo"**, al lado de la de
convenio y sin tocarla (`grilla_bancaria.otros_del_recibo`):

- Cada concepto ajeno es un renglón en su sección, con el importe del
  recibo, en violeta y con "sin chequear" en la diferencia: se toma como dato.
- Un haber remunerativo arrastra sus aportes con el mismo % y el mismo tope,
  y la cuota sindical sobre todo el remunerativo (marcada como supuesto: el
  convenio no fija la base). Decisiones 1 y 2 de SDN.
- La diferencia de cada renglón y de cada total es recibo − (convenio +
  otros): si algo no cierra, es de convenio.
- Los reintegros (devolución de Ganancias) entran ahí con signo negativo, y
  la sección que dijo la IA vale tal cual y se corrige a mano (decisión 4).
- La columna "Recibo real" pasó a llamarse "Recibo leído IA" y "Esperado",
  "Convenio". La de "Otros" aparece solo si hay algo que poner.
- Los adicionales DEL convenio que no están tildados (cajero, título) siguen
  aparte, en rojo y con qué tildar: no son "otros", hay que elegirlos.

El CSV de casos suma la columna "otros". Plataforma 0.46.01.

Primera vuelta de SDN sobre la columna, el mismo día: sin las aclaraciones en
violeta debajo de cada renglón (ensuciaban la tabla; la aclaración de alcance
de arriba ya lo dice) y "Recibo leído IA" antes que "Otros del recibo".

### Ajustar al recibo también los adicionales (2026-10-13)

SDN: en casos claros, como función cajero y falla de caja leídas del recibo
sin "Cajero" tildado, la calculadora tiene que proponer el ajuste igual que
hace con la categoría, en vez de solo decir "Tildá «Cajero»".

`grilla_bancaria.ajuste_sugerido(codigo, importe, esperado)` dice qué control
tocar cuando el recibo no deja dudas, y `comparar` lo agrega como `ajuste` a:

- los renglones que el recibo trae y la calculadora no tiene elegidos
  (cajero y falla de caja → Cajero; falla en moneda extranjera; guardería;
  Día del Bancario; título y zona si el importe es uno de la grilla;
  conectividad por modo o por días; cuota con su %; Ganancias con su importe);
- y los que difieren por un control mal elegido: ROE (el tramo que da ese
  importe con la base del esperado, solo si es uno), título, zona y
  conectividad.

Un importe que no es de la grilla no se adivina: queda sin botón y con el
"Tildá…" de antes. En pantalla, un botón chico de contorno en el renglón
(↳ Tildar «Cajero») y, en el recuadro de la IA, la lista con "Ajustar todo al
recibo". Nunca se aplica solo, como la categoría. Plataforma 0.47.01.

### Botones del chequeo y edición plegada (2026-10-13)

SDN: "Analizar con IA Colm3na" pasa primero y destacado, con el isotipo de
Colm3na (`static/icons/favicon-64.png`), y "Chequear recibo" pasa a
"Chequeo manual recibo". Después de leer con IA, la edición de importes
(totales impresos y renglones que la calculadora no tiene) queda plegada en
"Editar importes del recibo": lo leído ya está en la tabla y tenerla abierta
confundía. Con el chequeo manual se abre sola. Guardar caso sigue a la
vista. Plataforma 0.47.02.

### Calculadora bancaria v2 (2026-10-14)

SDN: llevar a la calculadora la fluidez que ya tiene la v2 del Panel (Preact
y movimiento), sin riesgo: una v2 copia, con un botón de ida y vuelta desde
la v1, hasta reemplazarla. Mismo criterio que `PLAN_DASHBOARD_V2.md`.

- **Dónde**: `/entornos/herramientas/calculadora-bancaria-v2`, misma puerta
  que la v1 (`_exigir_landing` + pase; 404 en demo). Plantilla
  `calculadora_bancaria_v2.html`, módulos en `static/calc_v2/` (`app`,
  `piezas`, `movimiento`, `html`) y `calc.css`. Preact y htm son los mismos
  vendoreados de la v2 del Panel; el importmap
  (`main._importmap_calculadora_v2`) les pone el sello `?v=` y precarga todo.
- **Sin cálculo nuevo**: pide a las mismas rutas
  `/api/entornos/herramientas/bancaria/*`; el servidor sigue decidiendo.
- **Lo que se mueve** (skill `emil-design-eng` + "Movimiento" de
  `diseno-mi-trabajo`, solo con los tokens de `movimiento.css`):
  los importes corren de su valor anterior al nuevo (`--mov-cambio`, curva
  de `--ease-mueve`, interrumpible) con un destello breve que dice qué
  cambió; el ✓ se dibuja con trazo; las filas entran en cascada corta y un
  adicional que se tilda entra solo; el input del recibo leído se enmarca en
  verde, amarillo o rojo; el **veredicto** (convenio + otros contra el
  recibo) tiene una barra con un segmento por valor comparado y, si todo
  coincide, una luz lo cruza una vez; lo que toca un "Ajustar al recibo" se
  ilumina para que se vea qué cambió; las pestañas tienen una marca que se
  desliza; las tarjetas tienen retícula de colmena, grano, filo de luz y una
  luz que sigue al mouse (en su propio nodo, con `transform`, para no
  recalcular la tabla). Con "reducir movimiento" quedan solo fundidos.
- Medido en el navegador: al cambiar la categoría el neto corre en ~800 ms.
- Tests: `test_calculadora_bancaria_v2.py` (puerta, importmap y precarga, ida
  y vuelta, imports, nada de `innerHTML`, mismas rutas, tokens). Plataforma 0.48.01.

## Las propuestas de la calculadora se ven (2026-10-14, Plataforma 0.48.02)

SDN probó la v2 con el recibo 04 (Jefe de Sección, cajero, ROE "más de 25%")
y dijo que solo proponía la categoría. No era así: el servidor proponía
Cajero y el ROE (`grilla_bancaria.ajuste_sugerido`; el caso 3 guardado en
Pruebas tiene la misma lectura, y el robot con esa lectura muestra los tres),
pero las cápsulas "↳ Tildar «Cajero»" iban en el mismo ámbar que todos los
botones y, en la caja de la IA, los ajustes eran una lista de texto con un
solo botón. El problema era de lectura de la pantalla, no de cálculo.

- Color propio, `--propuesta` (fucsia): no se confunde con el ámbar de los
  botones ni con el amarillo de las diferencias leves, que son permanentes.
- Una propuesta pendiente titila: un halo en su propia capa (opacity y
  scale, `calc(--mov-correr + --mov-lento)`), quieto al pasar el mouse y sin
  animar con "reducir movimiento". Es lo único que se mueve solo.
- La caja de la IA da un botón por ajuste, más "Ajustar todo" si hay varios.
- El veredicto dice "N ajustes propuestos por el recibo ↓" y lleva al primero.
- SDN eligió la v2: la pestaña Herramientas de `/entornos` la abre; la v1
  sigue a un botón de distancia.

## El Asistente de trámites como Herramienta de /entornos (2026-10-16, Plataforma 0.49.01)

Rama `feature/asistente-tramites`, plan `PLAN_ASISTENTE_TRAMITES.md` (D1–D10,
acordado el mismo día). El prototipo HTML de Chat (`docs/chat/2026-10-16-asistente-tramites-prototipo.html`)
pasó a ser una Herramienta de `/entornos`, al lado de la Calculadora bancaria,
con la IA del lado del servidor y el motor en Python.

**La IA propone, el código arma (D1).** `asistente_tramites.py` es un módulo
PURO (no importa `db` ni `main`): las catorce preguntas del onboarding con
sus opciones y su `cuando` como dato, el catálogo de lo que Colm3na tiene
(tipos de campo, anchos, controles, estados), la lista cerrada `BRECHAS` de
lo que no tiene (con nivel ajuste/desarrollo, esfuerzo, salida provisoria y
recomendación), y el motor: `sanear_propuesta` (toda propuesta, de la IA o del
navegador, entra por acá y lo que no está en el catálogo se descarta),
`circuito` (carriles, nodos, flujos y datos, traducción fiel del prototipo),
`brechas_de`, `configuracion` (módulos, áreas, pase y los formularios con la
forma exacta de `main._campos_tramite_validos`), `preparar` (configurar /
ajuste / desarrollo, y con el sindicato elegido dice qué módulo o área YA
existe y cuál falta), `instruccion`, `mensajes_estados` y `exportar` (el JSON
`colm3na.tramite` v1). `test_asistente_tramites.py` compara el catálogo contra
las constantes reales (fail-closed: un tipo de campo nuevo en el constructor
hace fallar el test), verifica que cada campo exportado pase por el saneo del
constructor sin cambiar, y tiene al **kit escolar de La Bancaria como caso
dorado**: el JSON que genera el motor es idéntico, byte a byte, al que generó
el prototipo (`docs/chat/2026-10-16-ejemplo-kit-escolar.colm3na.json`).

**La llamada a la IA** (`asistente_tramites_ia.py`): una herramienta con
esquema cerrado (`proponer_tramite`, las respuestas son enumeraciones de las
preguntas y los campos son tipos del catálogo), `tool_choice: any`, `effort:
low`, prompt de sistema con caché, cliente inyectable para los tests y la
duración medida pegada a `messages.create`. Cuarto uso de IA
`asistente_tramites` en `precios_ia.USOS` (default `claude-sonnet-5`), columna
`modelo_asistente_tramites` en `ConfiguracionPlataforma` (migración
`d4e8b2a1c7f3`) y elegible en `/plataforma` → Uso de IA → Modelos. Cada llamada
queda en `UsoIA` con tipo `herramienta`, a nombre del sindicato elegido; si la
API contestó pero no propuso nada, el uso igual se registra (ya se pagó).

**Las rutas** (`/api/entornos/herramientas/asistente/*`, puerta
`_exigir_herramientas`, 404 en Demo): `catalogo` (preguntas, capacidades,
brechas, sindicatos del entorno, si hay IA), `entender` (la IA; sin cliente,
`{"disponible": false}` y la pantalla sigue a mano), `resolver` (el motor, se
llama en cada cambio de respuesta con 250 ms de debounce), `preguntas-extra`
(entre 4 y 8 preguntas sobre casos borde), los casos (`CasoHerramienta` con
`herramienta="asistente_tramites"`, el resultado y el JSON se RECALCULAN al
guardar), `brechas` (el inventario: cada brecha con cuántos casos no
descartados la pidieron, de qué sindicatos y cuándo fue el último) y el CSV.

**La pantalla** (`templates/asistente_tramites.html` + `static/asistente_tramites/`,
Preact sin build con el importmap `_importmap_asistente_tramites`): las cuatro
etapas del prototipo, el diagrama BPMN simplificado dibujado en SVG desde lo
que manda el servidor (`circuito.js`), la vista "lo que ve el afiliado", la
vista previa con el teléfono del constructor, "Antes de crearlo" con el
estado de cada ítem de configuración, y las pestañas Casos y Brechas. Lo que
la IA propuso se marca en fucsia (`.marca-ia`, el color de las propuestas de
la Calculadora) hasta que se confirma. El estado vive en `localStorage` para
retomar donde se dejó. Tests: `test_asistente_tramites_api.py` (rutas, IA
simulada, casos, inventario), `test_asistente_tramites_v2.py` (importmap,
sin `innerHTML`, tokens de movimiento, rutas) y el robot
`e2e/test_robot_asistente_tramites.py` (las cuatro etapas sin IA, guardar y
encontrar el caso). Probado además en Chromium contra uvicorn local: las
catorce preguntas, el resultado completo y las dos pestañas sin errores.

**Lo que se encontró de paso.** Un formulario encadenado no solo aparece en
"Iniciar trámite": `origen_tramite_id` es opcional en `/api/tramite`, así que
se puede ENVIAR sin trámite de origen ni aprobación previa (la brecha
`encadenado` lo dice ahora). Y el orden de `db.ESTADOS_TRAMITE` (respondido
antes que espera_info) no es el cronológico que la pantalla muestra: el
asistente usa el suyo y el test compara conjuntos.

**Queda para después** (fuera de este bloque, en orden): el importador del
JSON (contrato en `docs/chat/2026-10-16-contrato-importacion-tramites.md`,
después de probar con trámites reales de La Bancaria), la entrada por foto o
PDF del formulario actual, y el uso desde el panel del sindicato.

## Listas del sindicato (2026-10-16, Admin 0.54.01)

Bloque 1 de `PLAN_LISTAS_VALIDACIONES.md` (rama `feature/listas-sindicato`).
Lo que el sindicato tiene en sus planillas y Colm3na no: el grupo familiar de
cada afiliado, su fecha de afiliación, quiénes están en una lista. Es la base
sobre la que el bloque 3 monta las validaciones de fuente `funcion` (el DNI
del chico contra el grupo familiar, la antigüedad para habilitar un trámite).

**Plantillas tipadas sobre una tabla genérica (D1).** `listas.py` es puro:
`PLANTILLAS` (grupo familiar, datos del afiliado, lista simple) declara las
columnas con tipo (cuil / dni / texto / fecha) y cuáles son las claves de
búsqueda —la primera es SIEMPRE el CUIL del afiliado—; `csv_modelo` arma el
archivo para completar (con punto y coma, que Excel en castellano abre sin
pelear) y `parsear_csv` lee lo que subió el admin: detecta el separador,
acepta la cabecera por clave o por rótulo, decodifica UTF-8 o Latin-1,
normaliza (CUIL con `cuit.normalizar`, fechas DD/MM/AAAA → ISO) y valida FILA
POR FILA (módulo 11 del CUIL porque acá el número NACE, DNI de 6 a 9
dígitos, fecha legible, claves repetidas), devolviendo las filas buenas y
los errores con su línea. Nunca escribe. En la base, `ListaSindicato`
(plantilla + nombre + seccional, columnas, quién y cuándo) y `FilaLista`
(clave1, clave2, datos JSONB) con índice por claves — migración
`e5f1c3a9b2d4`. Una plantilla nueva es una entrada en `PLANTILLAS`, no un
modelo nuevo.

**Ensayo y reemplazo entero (D5).** `POST /admin/lista/cargar` sin
`confirmar` parsea y cuenta (cuántas filas entran, cuáles tienen error, las
primeras cinco como quedan) y no escribe nada; con `confirmar`, las filas
válidas REEMPLAZAN la lista entera (misma plantilla + nombre + seccional), en
una transacción. El ensayo y la carga usan el mismo parseo: lo que el ensayo
muestra es exactamente lo que la carga escribe. Sin filas válidas, 422.

**Pestaña propia, permiso `listas`, alcance por seccional.** Sección nueva
en `permisos.SECCIONES` (grupo Padrón, sin módulo, como Trabajadores): la
tienen los dos roles de administrador y se puede dar a un área. Las rutas
entran al gateo fail-closed de `PERMISOS_RUTAS`. Un Admin de Seccional
carga solo sobre la suya (nunca una lista global, que es del administrador
general), ve solo las suyas (el recorte va EN LA CONSULTA,
`db.listas_del_sindicato(sid, alcance)`), y no abre, baja ni borra una
ajena. `db.buscar_en_lista` ya está escrita para el bloque 3: busca en las
listas de esa plantilla que valgan para todos o para la seccional del
afiliado.

**La pantalla**: las plantillas con su descripción, columnas y "Descargar
modelo"; el formulario de carga (plantilla, nombre, para quién vale,
archivo) con "Ensayar (no guarda nada)" y recién después "Confirmar y
reemplazar"; la tabla de listas cargadas con Ver (las primeras 200 filas),
Descargar (lo cargado tal cual quedó, para corregir y volver a subir) y
Borrar. Probada en Chromium contra uvicorn local: subir el modelo con una
fila rota, ensayar (2 entran, 1 con error), confirmar y verla cargada.
Tests: `test_listas.py` (parseo, permiso, ensayo sin escritura, reemplazo,
alcance, aislamiento, cada plantilla con su propio modelo).

**Queda del plan**: bloque 2 (las dos fechas en el padrón), bloque 3 (la
fuente `funcion` en `validaciones_tramite`, requisitos y campo calculado),
bloque 4 (en vivo con tope) y bloque 5 (las brechas del asistente).

## Las dos fechas del padrón (2026-10-16, Admin 0.54.02, Trabajador 0.45.07)

Bloque 2 de `PLAN_LISTAS_VALIDACIONES.md` (rama `feature/padron-fechas`,
decisión D4). La fuente `sistema` de las validaciones (bloque 3) necesita
dos datos que el padrón no tenía: desde cuándo está afiliada la persona a
ESTE gremio y cuándo nació. Se guardan como hechos, nunca como derivados:
la antigüedad y la edad se calculan en la validación que las pide, con la
fecha del día de Buenos Aires (`fechas.hoy`), y no envejecen en la base.

**Cada fecha va a su dueño.** `Trabajador.fecha_afiliacion` es del
empadronamiento (una persona se afilió a cada gremio en una fecha
distinta) y la escribe solo el sindicato: alta manual, edición y carga
masiva. `CuentaTrabajador.fecha_nacimiento` es de la PERSONA y sigue la
regla del nombre y el domicilio: la carga ella en el registro y en el
perfil, y el sindicato en Trabajadores solo si su padrón responde por la
cuenta (`db.padron_responde_por`). Una cuenta creada antes de entrar a
este padrón recibe la fecha de afiliación (que es nuestra) y no la de
nacimiento (que es suya). Migración `f6a2d4c8e1b7`, dos columnas de texto
ISO nulas.

**Cinco puertas, una sola regla de formato.** `main._fecha_formulario`
devuelve `""` si vino en blanco, ISO si es una fecha (AAAA-MM-DD o
DD/MM/AAAA, vía `listas.normalizar_fecha`) y `None` si no se entiende; y
en las cinco puertas el `None` corta antes de escribir: `err=fecha` en el
alta y la edición, línea omitida (y contada, con la línea a la vista) en
la carga masiva, 400 en el perfil y `error=fecha` en el registro, contado
como fallo de la IP como el domicilio (si no, un CUIL ajeno con una fecha
rota se distinguiría de uno propio). Nada se guarda como texto cualquiera.

**En blanco significa lo mismo que el resto de los campos de esa
pantalla.** En la edición y en el perfil la persona está viendo el valor
cargado, así que en blanco borra; en el alta, la carga masiva y el
registro, en blanco es "no lo completé" y no toca lo que ya hubiera.

**La carga masiva las lleva al final.** Columnas 12 y 13
(`fecha_afiliacion`, `fecha_nacimiento`), para que una planilla armada
antes entre sin cambios. En un CUIL que YA está en el padrón, la línea
actualiza su fecha de afiliación (es del empadronamiento, siempre de este
gremio) y se cuenta en `fechasactualizadas`; la de nacimiento no, porque
en esa línea no se tocan los datos de la persona. De paso la pantalla
pasó a decir cuántos mails del padrón actualizó (`mailsactualizados`
viajaba en la URL desde PLAN_REGISTRO y nadie lo mostraba).

Lo que ve cada uno: el admin tiene los dos campos en el alta y la edición
(precargados al editar) y "afiliado desde" bajo el estado en el listado;
el afiliado, "Fecha de nacimiento (opcional)" en el registro y en el
perfil. El registro y el perfil siguen pidiendo los mismos campos
(`test_datos_personales` compara las firmas). Tests: `test_fechas_padron.py`
(11: las cinco puertas, la fecha ilegible en cada una, la cuenta ajena y
la planilla vieja).


## Validaciones por función en Trámites (2026-10-16, Admin 0.55.01, Trabajador 0.46.01)

Bloque 3 de `PLAN_LISTAS_VALIDACIONES.md` (rama `feature/validaciones-funcion`,
decisiones D2, D3 parcial, D6). Hasta acá una validación de formulario solo
comparaba el campo con un valor fijo o con otro campo. Ahora puede mirar
AFUERA del formulario: una fila de una lista del sindicato (bloque 1) o un
dato del padrón (bloque 2), y evaluar una fórmula escrita como las Reglas de
control. Es la fase 2 y 3 de validaciones del BACKLOG en una sola fuente,
`funcion`.

**El contrato** es el del plan: `{fuente: "funcion", origen: lista|sistema,
lista, clave2, trae, formula, operador, valor, mensaje, bloquea, en_vivo}`.
`trae: "existe"` es "el DNI está en el grupo familiar"; `trae: <columna>` +
operador es la comparación simple; `formula` es la general. **El CUIL de la
sesión es SIEMPRE la primera clave** de toda búsqueda en una lista: nunca
viene del formulario (`db.contexto_validaciones` lo toma de la sesión, y el
test prueba que Ana no puede usar la familia de Juan). La segunda clave es
un campo del formulario, por orden (como las reglas de consistencia) y puede
ser el mismo campo que se valida, que es el caso típico.

**La fórmula se parsea con `ast` y se recorre a mano**, como
`validador._ev_nodo` (XSK H-0005), en un evaluador propio de
`validaciones_tramite` (`_ev`): números, textos entre comillas, los tres
espacios de nombres (`campo.<etiqueta_normalizada>`, `lista.<columna>`,
`sistema.<dato>`), aritmética, comparaciones encadenadas, `y` / `o` / `no`
(se traducen a los operadores de Python sin tocar lo que va entre comillas)
y nueve funciones cerradas (`hoy`, `dias_entre`, `meses_entre`,
`anios_entre` en unidades CUMPLIDAS, `min`, `max`, `redondear`, `largo`,
`existe`). Cualquier otra cosa es SyntaxError. **Los nombres de los campos
los arma el servidor** (`nombres_de_campos`, ruta
`POST /admin/tramite-tipo/nombres`) y no el JS: es la misma función que
después evalúa, y dos normalizaciones distintas serían un nombre que el
constructor muestra y la fórmula no encuentra. Una fórmula que nombra algo
que no existe **no se guarda** (`error_de_formula`, contra un namespace de
juguete con los nombres reales: el mismo criterio que `error_de_expresion`
en las Reglas). Un dato que falta (`None`) en una cuenta o una comparación
hace que la validación NO pase: nunca vale 0.

**Lo que mira el sistema** (`DATOS_SISTEMA`): en el padrón, activo,
registrado, seccional, provincia, localidad, nivel de fiabilidad, recibos
verificados, color del semáforo y las dos fechas del bloque 2. Lo arma
`db.contexto_validaciones(sid, cuil, tipo, valores)` en UNA sesión, y
además trae de antemano las filas de lista que el envío va a necesitar
(`busquedas_necesarias`): la evaluación queda pura y el request no abre una
sesión adentro de otra (regla del 2026-09-19).

**Requisitos para iniciar** (`TipoTramite.requisitos`, migración
`a9c4e7f2d1b6`): la misma validación, sin segunda clave y siempre
bloqueante, que se evalúa al enviar (y en el bloque 4, al abrir). **Campo
`calculado`**: un tipo de dato nuevo cuya única validación es la fórmula
que dice qué se muestra; el servidor lo calcula en `/api/tramite`, lo guarda
como respuesta y **lo que mande el navegador se ignora**. Si no se puede
calcular, queda vacío con un aviso al operador. En la app del afiliado se
dibuja como un campo de solo lectura ("Se calcula al enviar").

**El banco de pruebas prueba contra un afiliado real.** Sin un CUIL de
prueba, las validaciones por función y los requisitos no se evalúan y la
respuesta lo dice (`sin_contexto`), en vez de dar un verde que no vale.
Con el CUIL, se usa el padrón y las listas reales del sindicato. El
constructor dibuja las filas por función en violeta (lo que mira afuera del
formulario), con el origen, la lista, la segunda clave, qué se controla
(que esté / un dato / una fórmula), el comparador, el mensaje, Bloquea /
Avisa y la marca "en vivo" (que el bloque 4 hace funcionar), más una ayuda
desplegable con todos los nombres y funciones y un `datalist` sobre el
campo de la fórmula. `__formula` es una marca SOLO del constructor ("lo que
se mira es una fórmula", aunque todavía no se haya escrito); el servidor la
lee como vacío.

Lo que NO cambió: el constructor de empresa (D7, segunda vuelta) no ofrece
funciones ni calculados; la validación en vivo del afiliado (`tvEvaluaCampo`)
sigue siendo solo de las fijas, porque las de función necesitan al servidor
(bloque 4). El asistente de trámites conoce el tipo `calculado` pero no lo
propone (`TIPOS_QUE_PROPONE`). Tests: `test_validaciones_funcion.py` (11:
motor, saneo, evaluación con contexto simulado, alta por la ruta, banco de
pruebas con CUIL, envío frenado por la lista y por el requisito, calculado
guardado por el servidor) y el humo con Playwright del constructor y del
afiliado.


## Validación en vivo y requisitos al abrir (2026-10-16, Trabajador 0.46.02)

Bloque 4 de `PLAN_LISTAS_VALIDACIONES.md` (rama `feature/validaciones-en-vivo`,
decisión D3). Hasta acá las validaciones por función se evaluaban solo al
enviar: el afiliado cargaba todo el formulario y recién al final se enteraba
de que el DNI no estaba en su grupo familiar. Ahora:

- **`GET /api/tramite/requisitos/{tipo_id}`, al abrir el formulario.** Si
  los requisitos del tipo no se cumplen para el afiliado de la SESIÓN, la
  app muestra los mensajes en vez de los campos (caja `tram-form-requisitos`,
  sin botón de enviar) -- postergar es no responder, y un formulario que se
  va a rechazar al final es peor que uno que dice por qué al principio.
  Misma respuesta trae los **calculados que ya se pueden completar** (los
  que no dependen de una segunda clave del formulario, como la antigüedad):
  se dibujan apenas se abre. Misma puerta que el envío
  (`_tipo_tramite_del_afiliado`: sesión, módulo, tipo activo de su
  sindicato y seccional).
- **`POST /api/tramite/validar-campo`, al salir del campo.** Solo las
  funciones que el admin marcó "en vivo", y la respuesta es **pasa / no
  pasa con el mensaje del admin, nunca la fila ni el dato que se miró**
  (`vt.evaluar_campo_en_vivo`; el test lo verifica sobre las claves de la
  respuesta). Recalcula además los calculados que usan ese campo como
  segunda clave (la edad del chico aparece al escribir el DNI). **Diez
  intentos por sesión y formulario** (`main._intentos_en_vivo`,
  `EN_VIVO_MAX_INTENTOS`; después, 429): es lo que impide usar la respuesta
  para enumerar una lista probando DNI. El contador se limpia con el envío
  que ENTRA, no con uno rechazado. Del lado del navegador, un 429 apaga las
  consultas (`enVivoAgotado`) y el afiliado sigue hasta el envío, donde todo
  se evalúa igual: es cortesía, el servidor decide al enviar.
- La validación en vivo de las fijas sigue siendo el espejo JS de siempre;
  la de función se pregunta al servidor solo si el campo pasó las fijas y
  tiene alguna marcada "en vivo" (o un calculado que depende de él).

Tests: `test_tramites_en_vivo.py` (6: motor, requisitos al abrir con y sin
cumplir, validar-campo sin fila, el tope de diez y su limpieza con el envío,
la app pide las dos rutas). Humo con Playwright: Juan ve el error al salir
del DNI y la edad al corregirlo; Ana ve los requisitos en vez de los campos.


## Cierre de Listas y validaciones: el asistente deja de marcar lo que ya existe (2026-10-16, Plataforma 0.49.02)

Bloque 5 de `PLAN_LISTAS_VALIDACIONES.md` (rama `feature/validaciones-cierre`).
El plan decía que al terminar, el Asistente de trámites dejara de marcar
como brecha `duplicados`, `lista` y `requisitos`. Se hizo con una
salvedad honesta:

- **`lista` y `requisitos` salieron de `BRECHAS`** porque existen. El
  control «contra una lista del sindicato» sobre un campo ya no es un
  `x_pendiente`: exporta una validación por función real (el dato tiene que
  estar en el grupo familiar, buscado por el CUIL de la sesión y por ese
  mismo campo, con aviso en vivo), que pasa entera por el saneo del
  constructor. Las respuestas a «¿Qué tiene que cumplir quien lo pide?»
  salen como `requisitos` del formulario en el JSON (`requisitos_colm3na`):
  antigüedad mínima (con `MESES_ANTIGUEDAD` = 6 como número de partida, la
  instrucción dice que se ajusta) y ser titular (`sistema.en_padron`). Lo
  que mira al familiar (tenerlo, su edad) no es un requisito del tipo sino
  una validación sobre el campo del DNI: la instrucción lo dice en un paso
  nuevo, «Requisitos».
- **`duplicados` quedó, más chica.** «Una sola vez» (`frecuencia: unica`)
  se cierra con un requisito sobre dos datos nuevos del sistema,
  `sistema.tramites_de_este_tipo` y `sistema.tramites_abiertos_de_este_tipo`
  (`db.contexto_validaciones` los cuenta por tipo; un formulario sin
  guardar tiene cero). Pero «no repetir por familiar o por período» (el
  mismo DNI dos veces) sigue sin existir: eso es unicidad por VALOR de un
  campo entre pedidos, y el BACKLOG lo conserva como la mitad mediana del
  punto 6.
- El JSON dorado del kit escolar se regeneró con el motor: la única
  diferencia es `requisitos` (ser titular) y las brechas que ya no están,
  anotada en el test. El contrato de importación suma `requisitos` a cada
  formulario.

Estado del plan: **los cinco bloques hechos** el mismo día en que se
acordó. Fuera del plan quedan, como decía: la tabla de columnas libres, la
carga incremental, la fuente `externa` (fase 4 del BACKLOG) y la segunda
vuelta de empresa (D7).



## El asistente de trámites, más ágil, y once datos nuevos del sistema (2026-10-18, Admin 0.60.03, Plataforma 0.51.01)

Pedido de SDN probando el asistente: "hace demasiadas preguntas y en las
opciones pone opciones ridículas; siempre debe recomendar una y permitir
una respuesta; una vez hechas las preguntas no tiene sentido agregar otro
set al final; en los campos, un texto aclaratorio no obligatorio; tener en
cuenta las validaciones que los formularios ya tienen; y que el resultado
diga «usar la función X para validar así» o «desarrollar la función X que
haga tal cosa», en formato prompt". Decisiones tomadas de a una con él:
seis preguntas (la opción mínima), credencial vigente = código generado y
fecha no vencida (sin fecha, vigente), la aclaración es del asistente (no
una columna del formulario), y el prompt se suma como pestaña al lado de la
instrucción y las brechas, sin reemplazarlas.

**Seis preguntas, seis inferidas.** `PREGUNTAS` quedó con quién inicia,
quién recibe, aprobación, requisitos, cómo termina y cuántas veces. Las
otras seis que el motor necesita (segundo formulario, ventana, quién
entrega, cupo, listado, tercero) pasaron a `INFERIDAS`: la IA las completa
desde el relato, cada una tiene un valor por defecto y el analista las ve y
las corrige en "Lo que entendí", sin pantalla propia. Los dos
pseudo-pasos "actores" y "campos" dejaron de ser preguntas: los datos del
formulario son la etapa 4 (con el editor de actores plegado adentro) y el
flujo quedó en cinco etapas. **Toda pregunta tiene una recomendada**
(`recomendada` en el catálogo): si la IA no propuso nada, `sanear_respuestas`
la deja puesta y la marca en `recomendadas`, así la pantalla muestra
"Recomendada" o "Propuesto por la IA" y el analista confirma con un clic.
Y toda pregunta admite **una respuesta libre** (`nota_<clave>`, 300
caracteres) que viaja al prompt bajo "A confirmar con el sindicato".
**El segundo cuestionario se fue**: `preguntas_pendientes` devuelve solo
las dudas de la IA, la ruta `/preguntas-extra` y `asistente_tramites_ia.preguntas_extra`
no existen más, y las brechas se leen en el prompt con su salida provisoria.

**Por campo: aclaración, regla, fórmula y función nueva.** `sanear_campo`
acepta `aclaracion` (qué es el dato, para quien arma el formulario),
`regla` (qué hay que controlar, en una frase), `formula` (la regla escrita
con el catálogo) y `funcion_nueva` ("nombre: qué devuelve"). En
`campos_colm3na` la fórmula que compila contra los nombres del formulario
(`validaciones_tramite.error_de_formula`, con la lista Grupo familiar si
nombra `lista.`) sale como validación por función REAL, con el mensaje de
la regla y en vivo si mira la lista; la que no compila queda como
`x_regla` con el motivo; la aclaración va como `x_aclaracion` y la función
nueva como `x_funcion_nueva` (el importador ignora `x_`). **La IA conoce
el catálogo**: `PROMPT_SISTEMA` lleva los datos del sistema, las listas y
las funciones sacados de `validaciones_tramite.catalogo_funcion()`, con la
regla de proponer lo mínimo, no repetir lo que el padrón ya sabe y no
inventar datos que no estén ahí. Los requisitos suman la opción
"credencial vigente".

**El prompt** (`prompt_para_code`, pestaña "Prompt para Code" del
resultado): configuración en el panel, los campos con sus aclaraciones,
"Validaciones: usar lo que existe" (fijas, fórmulas con qué lista y si van
en vivo, requisitos), "A controlar sin función todavía", "Funciones a
desarrollar", "A confirmar con el sindicato" (notas libres y dudas) y las
brechas. Es texto para pegar en Claude Code o pasarle a quien arma el
formulario. La instrucción y la vista previa muestran también la
aclaración y las reglas de cada campo.

**Once datos nuevos del sistema** (`DATOS_SISTEMA`, los calcula
`db.contexto_validaciones` con el CUIL de la sesión, ninguno se guarda):
`credencial_vigente` (código generado y, si tiene vigencia, no vencida;
sin fecha, vigente), `numero_credencial`, `edad`, `antiguedad_meses`
(ambos con `meses_cumplidos` / `anios_cumplidos`, las mismas cuentas que
`meses_entre` en una fórmula), `ultimo_recibo_periodo`, `meses_sin_recibo`,
`ultimo_recibo_bruto` (el último recibo verificado por período, como la
portada), `empleador_cuit`, `empleador_nombre` (la razón social si el
sindicato tiene cargado ese CUIT), `tramites_abiertos` (de cualquier
formulario) y `dias_desde_ultimo_pedido_de_este_tipo`. Con esto "credencial
vigente y mayor de 18" es `sistema.credencial_vigente y sistema.edad >= 18`,
y "hasta el 30% del bruto" es `campo.monto <= sistema.ultimo_recibo_bruto * 0.3`.

JSON dorado del kit escolar regenerado (lo único que cambió es
`pendientes.preguntas`, que ya no trae el segundo cuestionario). Tests:
`test_asistente_tramites` (65: preguntas y recomendadas, prompt con usar /
desarrollar / a controlar), `test_asistente_tramites_api` (15: el catálogo
en el prompt de la IA, la ruta que se fue), `test_asistente_tramites_v2`,
`test_validaciones_funcion` (12: los once datos contra el padrón, los
recibos y el empleador, la credencial vencida y sin fecha) y el robot
`e2e/test_robot_asistente_tramites.py` con el flujo de cinco etapas. Humo
con Playwright: sin relato las recomendadas quedan puestas, la respuesta
libre, la aclaración, la fórmula y la función nueva llegan al prompt.

## Una clave por persona en el panel (2026-10-17, Admin 0.56.01, Plataforma 0.50.01)

**El síntoma.** SDN dio de alta en La Bancaria a un usuario de área de la
seccional Lomas de Zamora (CUIL 27000000006, área Secretaria General) y la
persona no podía entrar. La pantalla de Usuarios lo mostraba bien: rol, área,
seccional, "afiliado" y "clave pendiente".

**La causa.** El alta impedía repetir un CUIL dentro de un sindicato, pero no
entre sindicatos, y cada `UsuarioSindicato` guardaba su propia clave. El login
de `/admin` buscaba ese CUIL en TODOS los sindicatos, se quedaba con la
primera fila (sin `ORDER BY`: en Postgres el orden no está garantizado) y
probaba la clave solo contra esa. Reproducido en una base descartable: con el
CUIL solo en La Bancaria entra; con el mismo CUIL también en otro sindicato,
uno de los dos recibe "Usuario o clave incorrectos". La definición del
proyecto era otra: un CUIL, una clave, y si trabaja en más de un lado elige
después del login, como el afiliado con pluriempleo. Se cumplía para el
afiliado (`CuentaTrabajador`) y la empresa (`CuentaEmpleador`), no para el
panel. No se pudo confirmar contra la base de Pruebas: la política de red del
entorno de Code no deja llegar a `mitrabajo-pruebas.onrender.com`.

**El arreglo, con el mismo patrón que el afiliado.**
- `CuentaPanel` (una fila por CUIL) guarda la clave; `UsuarioSindicato` dice
  en qué sindicato trabaja la persona y con qué rol.
- El enganche `db._mover_clave_a_la_cuenta` (`before_insert` del modelo) lleva
  la clave de un alta a la cuenta solo si la persona no tenía, y deja la fila
  vacía. Vive en el modelo porque hay cinco puertas de alta (panel,
  plataforma, `cargar_demo`, `cargar_bancaria`, robots): ninguna puede crear
  una segunda clave. `medir_dashboard.py`, que inserta con SQL a mano, crea la
  cuenta él mismo.
- **La clave la fija el primer sindicato.** Si un segundo sindicato suma a la
  persona, la clave inicial del formulario se descarta y el aviso lo dice
  (`ok=usuariocuenta`). Si se usara, el admin de un gremio entraría al panel
  de otro con una clave elegida por él.
- Login: valida contra la cuenta; con un solo usuario activo entra directo,
  con varios va a `/admin/elegir` (token firmado de 10 minutos, propósito
  `elegir_panel`; el `usuario_id` elegido se valida contra los de esa
  persona). "Cambiar de sindicato" en la portada vuelve al selector sin pedir
  la clave. Clave correcta sin usuarios activos contesta igual que una clave
  mala.
- Aislamiento: el sindicato no ve en qué otro gremio trabaja la persona. Se
  probó mostrarlo y se sacó. Lo ve plataforma, en la sección nueva "Usuarios
  de los paneles" (una fila por CUIL, sus sindicatos con rol y el estado de la
  clave), que responde a otra observación de SDN: `/plataforma` no tenía un
  listado general de usuarios de admin.
- El reseteo transitorio de plataforma escribe la cuenta (`db.fijar_clave_panel`).
- La etiqueta "clave pendiente" pasó a "clave inicial" o "sin clave", leída de
  la cuenta. El panel todavía no obliga a cambiarla ni deja que la persona
  cambie la suya: queda como pendiente.

**Migración `b8d2f6a4c1e9`.** Crea la tabla, completa `cuil = usuario` en filas
viejas solo si el usuario es un CUIL de 11 dígitos, y por cada CUIL copia la
clave de su fila ACTIVA más vieja (la del primer sindicato, que es la que la
regla nueva hubiera conservado). Si una persona tenía claves distintas, la del
sindicato más nuevo deja de valer y plataforma se la puede restablecer.
Después vacía `clave_hash` de todas las filas. Ensayada ida y vuelta con datos
(dos claves distintas, fila inactiva más vieja, fila sin `cuil`, login que no
es CUIL). La demo cargada de cero entra con los once accesos de panel
documentados.

Tests: `test_cuenta_panel.py` (11). Se ajustaron `test_admin_usuarios.py`, las
exentas de `test_areas_rutas.py`, el inventario de `test_regularizar_cuit.py`
(la cuenta es una columna de CUIL más que se regulariza) y la clasificación de
`test_cuit_puertas.py`.

## El alta de usuario consulta el padrón, y la auditoría del alcance (2026-10-17, Admin 0.57.01)

**Lo que preguntó SDN.** Si el alta de un usuario en Áreas y Usuarios falla
"por CUIL inválido" cuando la persona no está primero en Trabajadores, y si
convenía mover el alta del padrón a esa pestaña y eliminar Trabajadores.

**Lo primero: no.** Las dos altas usan la misma `_cuil_mal` (módulo 11 y
prefijo de persona) y ninguna consulta la otra tabla; el test de ayer da de
alta un usuario que no está en ningún padrón. El número que rebotó,
2301010101014, tiene 13 dígitos; sus dos recortes de 11 tampoco cumplen el
módulo 11 (el válido es 23010101018). La ilusión de dependencia viene de que
un CUIL copiado del padrón ya pasó la validación al entrar, o entró por un
lote (inválido a propósito) que escribe directo.

**Lo segundo: tampoco**, y quedó dicho en la conversación: Trabajadores es
el padrón (miles de afiliados, sección del grupo Padrón que se da a un área
y se recorta por seccional, siempre visible) y Áreas y Usuarios es el equipo
del gremio (decenas de operadores, la única sección que no se puede dar a
un área). Dos credenciales distintas, dos "Restablecer clave" con efectos
distintos sobre la misma persona si vivieran en una pantalla. Lo que sí
molestaba era tipear el CUIL dos veces: eso se resolvió con dos piezas
chicas.

- `GET /admin/usuario/padron?cuil=` (sección `areas_usuarios`): si está en
  el padrón de ESTE sindicato devuelve nombre y seccional, si ya es usuario,
  y si ya tiene clave del panel por otro sindicato. Un admin de seccional no
  lee el padrón de otra delegación por acá (`fuera_alcance`, sin nombre). Un
  CUIL que no está no revela nada más que eso.
- En el formulario, al salir del campo CUIL, el aviso completa nombre y
  seccional si faltan, y si la persona ya tiene clave del panel deja de
  exigir la clave inicial (que el servidor igual descarta).
- En la fila del padrón, "Dar usuario del panel" (solo si administra, dentro
  del alcance y si la persona todavía no es empleada del sindicato) abre el
  alta con CUIL, nombre y seccional puestos, por la URL: el mismo `sub=`
  que ya usa el servidor al volver de un alta.
- Tests: `test_alta_usuario_padron.py` (8).

**Lo tercero, lo grave: el Admin de Seccional ve y toca todo el sindicato
en la mitad del panel.** Se midió con datos (lote de La Bancaria, un admin
local creado por la ruta real, comparado sección por sección con el
general). Recortan bien Trámites (431 de 2.000), Notificaciones (89 de 200),
Reportes (389 de 1.597), Encuestas, Listas, Seccionales, Usuarios y toda
acción sobre un afiliado de otra seccional. No recortan: Trabajadores (lista
los 100 del padrón, da de alta y carga masiva en otra seccional), Noticias y
Beneficios (lista todo, edita y borra ajenas; al editar una ajena la
redirige a su seccional), formularios de trámite (crea, edita y borra
globales: el chequeo solo corre si la seccional vino cargada) y el Panel
Sindical entero (5.000 recibos, filtros con las seis seccionales, explorador
y mapa). Empleadores no tiene seccional (N11) y el catálogo del sindicato
tampoco: son decisiones. El plan de corrección, por bloques, sin migraciones
y con la regla de "fail-closed" que ya existe, está en
`PLAN_ALCANCE_SECCIONAL.md`. Sobre "ve todos los trámites" en Pruebas: en el
código la bandeja recorta; si ahí ve todos, revisar si Lomas de Zamora tiene
"ve todas" tildado o si el usuario es administrador general.

## Alcance del Admin de Seccional, bloques 0 a 2 (2026-10-17, Admin 0.58.01)

SDN aprobó `PLAN_ALCANCE_SECCIONAL.md` con las dos decisiones: Empleadores
(a), el admin local no los ve; catálogo (a), solo lectura. Y aclaró que
Lomas de Zamora tiene "ve solo la suya": la excepción de `ve_todas` no
explica lo que vio en Trámites, que sigue abierto (ver abajo).

**Bloque 0, la red.** `test_alcance_seccional_panel.py` lleva
`ALCANCE_POR_PREFIJO`: cada prefijo de ruta `/admin/*` con su relación con
la seccional (`seccional` recorta o exige alcance, `sindicato` es del
sindicato entero, `entrada` login y pantallas). Una ruta nueva sin
clasificar hace fallar el test, y un prefijo que no calza con ninguna ruta
también. Mismo criterio fail-closed que `PERMISOS_RUTAS`.

**Bloque 1, Trabajadores.** `db.padron_del_sindicato(s, sid, alcance)`
recorta en el `WHERE` (`seccional_id IN alcance`; `set()` devuelve vacío);
es la única lectura del padrón del panel, así que el "Dar usuario del
panel" y cualquier pantalla futura heredan el recorte. Plataforma sigue
llamando sin alcance. En el alta, `_seccional_en_alcance` decide la
seccional de quien está acotado: vacía = la suya (no puede crear "sin
seccional", que nadie acotado alcanzaría), otra = 403; y la edición exige
alcance sobre la fila que ya existe. La carga masiva aplica lo mismo línea
por línea: sin seccional va a la suya, con otra queda omitida y la pantalla
dice cuántas (`fueraalcance`). El `<select>` del formulario ofrece solo
`seccionales_visibles` y, para el acotado, no ofrece "Sin asignar".

**Bloque 2, Noticias y Beneficios.** Dos reglas puras en `db.py`:
`publicacion_visible` (la ve si va a todas o alguno de sus destinos cae en
el alcance: la misma regla que el historial de Notificaciones) y
`publicacion_en_alcance` (la edita o borra solo si TODOS sus destinos caen
en el alcance: una global o una de otra seccional la toca solo el alcance
total). `noticias_del_sindicato` y `beneficios_del_sindicato` reciben el
alcance, filtran y marcan cada fila con `propia`; la plantilla dibuja
Editar y Borrar solo en las propias y en las otras dice por qué no. Las
cuatro rutas de escritura pasan por `_exigir_alcance_publicacion`. Antes un
admin local editaba una publicación ajena y, al guardarla, la redirigía a
su seccional, o la borraba.

Trece tests nuevos, cada bloque con su "el general sigue viendo todo".
Nada cambia para el administrador general ni para una seccional con
`ve_todas`.

## Alcance del Admin de Seccional, bloques 3 y 5 (2026-10-17, Admin 0.59.01)

**Bloque 3, formularios de trámite.** El alta pasa por
`_seccional_en_alcance`: para un acotado, seccional vacía = la suya (antes
vacía era GLOBAL y el chequeo de alcance ni corría), otra = 403. La edición
y el borrado exigen alcance sobre la seccional del formulario también cuando
es `None` (global): `_en_alcance` deja pasar un `None` solo al alcance total,
que es exactamente lo que N7 dice ("no edita los globales"). El borrado no
chequeaba nada. El listado (`tipos_tramite_del_sindicato(..., alcance)`) trae
los globales (le llegan a su gente) más los de su alcance, con la marca
`propio` para que la plantilla dibuje Editar y Borrar solo donde el servidor
los aceptaría; el `<select>` de "¿Quién lo ve?" ya no ofrece "global" al
acotado.

**Bloque 5, las dos decisiones de SDN.** `Empleador` no tiene seccional
(N11), así que un usuario acotado a una seccional sin `ve_todas` (admin
local o usuario de área) no tiene las cuatro secciones `emp_*`:
`db.permisos_efectivos` las descuenta (`permisos.SECCIONES_EMPLEADORES`),
resolviendo "acotado" con la misma sesión para no abrir otra. Con eso la
pestaña no se dibuja, las listas no se consultan y las rutas dan 403, todo
por el mismo camino de siempre. El catálogo (Conceptos, Reglas, Aprendizaje,
Convenio: `permisos.SECCIONES_CATALOGO`) queda en solo lectura para el
acotado: `_exigir_permiso_de_ruta` rechaza todo POST de esas secciones si
`db.es_acotado`, y la pantalla pone un banner en los cuatro paneles y
esconde las acciones (Aprendizaje entero, que es acción). Un Admin de
Seccional de una seccional con `ve_todas` no está acotado y conserva todo:
lo fija un test. `test_areas_seccional.py` pasó de "las mismas secciones" a
"las mismas menos Empleadores".

## Alcance del Admin de Seccional, bloque 4: el Panel Sindical (2026-10-17, Admin 0.60.01)

El bloque más grande del plan, y el que más pesaba en la auditoría: un
admin local veía los 5.000 recibos, los 2.000 trámites, las seis
seccionales en los filtros y en el mapa, y el explorador entero.

**Un solo lugar.** `dashboard.imponer_alcance(f, alcance)` se llama desde
`main._filtros_dashboard`, que ya era el único parseo de filtros del panel:
los once endpoints de agregados, el explorador y el mapa lo heredan sin
tocarlos uno por uno (igual que Encuestas con N18 y Reportes con su
`alcance`). La regla: `f["seccionales"]` pasa a ser lo pedido ∩ el alcance,
o el alcance entero si no pidió nada; una intersección vacía o un alcance
vacío se traduce a `[0]`, un id que no existe, así el SQL no devuelve filas
(un `IN ()` vacío no es SQL). Queda además `f["alcance"]`, porque el mapa
necesita distinguir el alcance IMPUESTO del filtro ELEGIDO: ignora el
segundo (el mapa es el selector) y respeta el primero
(`_seccionales_impuestas`), y además no dibuja las burbujas de las otras.

**Lo que recibe un id de persona chequea aparte.** Los cuatro detalles del
modal "Ver" (recibo, trámite, grupo de notificaciones y sus destinatarios,
consulta) reciben el alcance y devuelven `None` → 404 cuando la fila es de
un afiliado fuera de él o sin seccional (fail-closed, con `_en_alcance`
copiada en `dashboard.py` para no importar `main`). El catálogo de filtros
no ofrece las otras seccionales y el buscador de afiliados (`buscar_afiliados`,
`afiliado_por_id`) no las encuentra ni por id. El Asistente pasa por el
mismo `imponer_alcance` en `_validar`, y busca personas con el mismo
alcance: el modelo no puede pedir más de lo que el panel muestra.

**La v2 (Preact) queda cubierta sola**: usa los mismos endpoints. Nada
cambia para el general ni para una seccional con `ve_todas`; un test lo
fija con los KPIs del local iguales a los del general filtrado por su
seccional, y otro con el admin de una seccional `ve_todas` viendo los tres
recibos. Cinco tests nuevos; la regresión del panel (46 de `test_dashboard`,
cupo, concurrencia, v2, asistente, mapa, reportes, encuestas) en verde.

## Alcance del Admin de Seccional, cierre (2026-10-17)

Con los seis bloques en `main` se repitió la auditoría del mediodía, con la
misma base (lote de La Bancaria) y el mismo método. Los números, antes y
después, están en `docs/chat/2026-10-17-auditoria-alcance.md`: el padrón del
local pasó de 100 a 20, el Panel de 5.000 a 1.180 recibos y de 6 a 1
seccional en filtros y mapa, y las nueve escrituras ajenas que antes
pasaban (alta y carga masiva en otra seccional, editar y borrar
publicaciones ajenas, crear, editar y borrar formularios globales, el
catálogo, los detalles del Panel, las rutas de Empleadores) quedaron
bloqueadas. El general no cambió en nada. Seis PRs en el día (#135 a #139
más el de cierre), cada uno con su CI y su regresión; sin migraciones.

## Alcance del Admin de Seccional, bloque 7: lo que la pantalla ofrecía (2026-10-17, Admin 0.60.02)

El cierre del plan duró una hora. SDN entró en Pruebas con el Admin de
Seccional de Lomas de Zamora (23010101018) y lo vio elegir cualquiera de las
siete seccionales de La Bancaria como destino de una noticia, un beneficio,
una notificación o una encuesta. La auditoría de los bloques 0 a 6 había
medido lo que el servidor DEVUELVE (listas recortadas) y lo que ACEPTA
(escrituras ajenas rechazadas), y en los dos frentes estaba bien: los
destinos fuera del alcance se descartan (`_destinos_de_publicacion`,
`resolver_destinatarios` con `usuario_id`), y en Pruebas una notificación
"a Rosario" del admin de Lomas daba cero destinatarios. Lo que nunca se
midió fue lo que la pantalla OFRECE: las casillas iteraban `seccionales`
(todas las del sindicato) y no `seccionales_visibles`. El servidor tenía
razón y la pantalla mentía, que es exactamente lo que el código del
catálogo de permisos ya decía que no había que hacer ("ofrecérselo en
pantalla para después descartarlo en el POST sería mentirle"). Quedó como
regla 8 del plan.

De paso apareció un agujero real de servidor, el único del bloque:
`db.noticia_de_encuesta` creaba la `Noticia` que anuncia una encuesta sin
`destino_seccionales`, y en este modelo lista vacía es "a todas". Una
encuesta creada por un admin local lleva su seccional (N18), pero su
noticia salía a todo el sindicato. Ahora hereda la seccional de la
encuesta: `[seccional_id]` si la tiene, `[]` si la creó el general.

**Pantalla** (`templates/admin.html`): Noticias y Beneficios iteran las
visibles y, con una sola, en vez de casillas va "Va a tu seccional: X"
(sin input: el servidor fuerza el destino igual); Notificaciones y
Publicar encuesta muestran "Por seccional" solo con más de una visible,
con un aviso de alcance arriba del criterio y "A todo el padrón de tu
seccional"; el aviso de Seccionales "sin ubicación" cuenta las visibles.
Provincia, CUIT y CUIL siguen para el acotado: son filtros dentro de su
alcance y el preview dice el número real.

**Método**, pedido por SDN después del tropiezo: dos desarrolladores en
paralelo (servidor y pantalla, cada uno en su worktree), dos QA
independientes (uno de código, con intentos de escape por POST y búsqueda
de la otra seccional en todo el HTML del acotado y de un usuario de área;
otro de uso, un robot Playwright contra la demo local como Rosario, como
el general y como Prensa Córdoba, con capturas) y la aprobación final de
Code, que además repitió en Pruebas la verificación con 23010101018.
`test_alcance_seccional_pantalla.py` recorre TODOS los bloques de casillas
del HTML (no solo los conocidos) y falla si a un acotado se le ofrece un
id fuera de su alcance; `test_alcance_seccional_panel.py` suma los tres
tests de la noticia de la encuesta.

Lo que encontraron los dos QA, y se corrigió antes del merge: (1) al sacar
"Por seccional" para el acotado, Notificaciones (que no tiene criterio
"todos") le quitó al admin local la única forma de decir "a toda mi
seccional", y el general de un sindicato con UNA sola seccional también la
perdió; ahora el acotado ve primero "A toda tu seccional (X)" con su
casilla tildada y oculta, y el general con una seccional sigue viendo "Por
seccional" (el robot lo confirmó: 28 destinatarios de Rosario guardados).
(2) Un usuario de área sin el permiso Seccionales recibía un `TypeError`
de JS en cada carga del panel, anterior al bloque, porque el script de
georreferenciación enganchaba `form-seccional` sin comprobar que exista.
(3) El texto del modal "Avisale a los afiliados" decía que la noticia la
ve cualquiera; para el acotado ahora dice que es de su seccional.


## Cada dato explicado con un ejemplo, y los datos del asistente en tarjetas (2026-10-18, Admin 0.61.01, Plataforma 0.52.01)

Con 22 datos del sistema (`DATOS_SISTEMA`) el rótulo solo no alcanzaba:
SDN pidió que cada función esté explicada en unas palabras y con un ejemplo,
en el constructor y en el asistente, porque en varias no se sabe qué devuelve
ni cómo se compara. Y que el paso "Los datos" del asistente, que mostraba
cuatro cajas sueltas por fila, se rediseñe limpio con la skill de Emil
Kowalski, respetando la marca y sin perder un dato.

**Una sola fuente.** `validaciones_tramite.AYUDA_SISTEMA` (dato → grupo,
qué devuelve, ejemplo, qué significa), `AYUDA_FUNCION` (función → ejemplo,
significa) y `COMO_SE_COMPARA` (tipo → cómo se compara, en una frase).
`catalogo_funcion()` las expone (`grupo`, `devuelve`, `ejemplo`,
`significa` por dato; `grupos`; `comparar`), y de ahí leen las tres
pantallas y el prompt de la IA (`_catalogo_para_el_prompt`, que ahora lleva
el ejemplo de cada dato y de cada función). Fail-closed:
`test_cada_dato_y_cada_funcion_traen_su_ejemplo` exige una entrada por dato
y por función, y que **cada ejemplo compile** con `error_de_formula`
contra un formulario de prueba: una ayuda que enseña una fórmula rota es
peor que ninguna (el primer borrador tenía dos así: `hoy-180` es un límite
de los controles, no de las fórmulas, y `lista.fecha_baja` no existe).

**Constructor (`templates/admin.html`).** Tres lugares, todos del mismo
catálogo:
- la **línea bajo la fila** (`htmlAyudaElegido`, `.ct-fn-ayuda`): al elegir
  un dato del padrón dice "Devuelve sí / no. Vale sí o no. Como control…
  Ej.: `sistema.credencial_vigente` → tiene credencial generada y no
  vencida", con "Ver todos"; al elegir una columna de lista, el tipo y cómo
  se compara; al elegir "una fórmula", con qué se escribe. "Que esté en la
  lista" no lleva línea.
- el **`title` de cada opción** del select (`tituloDe`): el tooltip del
  navegador al recorrer la lista, antes de elegir.
- el **modal "Datos y funciones para las fórmulas"**
  (`#overlay-ayuda-funciones`, familia `.overlay-ayuda`, así movimiento.css
  y modales.js ya lo cubren; `renderAyudaFormula` arma su cuerpo): buscador
  (`filtrarAyudaFunciones`, por data-texto, esconde los grupos vacíos solo
  mientras hay texto), "Cómo se compara cada tipo", los campos de este
  formulario, el padrón por grupo (Padrón, Credencial, Recibos, Trámites,
  Domicilio), las listas y las funciones, cada uno con tipo, rótulo y
  ejemplo. "Ver todos" desde una fila abre el modal **en ese dato**
  (`data-ancla`, `scrollIntoView` y un resalte de 1,8 s). El `<details>`
  "Nombres y funciones para las fórmulas" que había al pie se reemplazó por
  una línea con el enlace al modal. Un detalle de CSS: los botones primarios
  de admin van en condensada mayúscula por una regla con trece `:not()`; el
  enlace `.ct-fn-mas` se sumó a esa lista de excepciones, que es el patrón
  de la hoja.

**Asistente (`static/asistente_tramites/app.js`, `Campos` y `Catalogo`).**
Cada dato es una tarjeta `.cp`: número en ámbar, la pregunta grande (16px,
600; un separador va en condensada mayúscula), abajo tipo / control /
opciones / obligatorio con rótulo chico en mono, y un renglón `.cp-det`
plegado, "Aclaración y control", que **resume en chips** lo que está
escrito (`.cp-chip`, con el valor entero en `title`) y abierto muestra los
cuatro campos con rótulo y ayuda (aclaración, regla, fórmula con `datalist`
y placeholder, función nueva) más "Ver los datos y las funciones, con
ejemplos", que abre el catálogo debajo. Los chips se esconden mientras el
detalle está abierto para no decir dos veces lo mismo. `Catalogo` es el
mismo contenido que el modal del constructor, en la colmena nocturna de la
herramienta, con buscador que filtra los tres grupos a la vez. Reglas de
`emil-design-eng` y de `diseno-mi-trabajo` aplicadas: se anima opacity y
translate al entrar (`fila-entra`, cascada con `--mov-escalon`), el chevrón
gira con `--ease-mueve`, el renglón plegable se aprieta (`scale: .995`),
hover solo con mouse, nada anima el alto, y con "reducir movimiento" quedan
fundidos. De paso se corrigió el `.catalogo` viejo, que tenía colores de
pantalla clara (gris `#5b6478`, código sobre `#f1eefa`) sobre el fondo
oscuro. htm no decodifica entidades: los `<=` del texto del catálogo van
como expresión `${"<= >= < > == !="}`, no como `&lt;=`.

**Verificado** con dos robots Playwright contra la app local (constructor:
línea de ayuda, title de la opción, modal abierto en el dato, buscador,
"sin resultados", enlace del pie; asistente: tarjetas, plegado y chips,
catálogo y búsqueda, y el prompt del resultado que sigue llevando
aclaración, regla, fórmula y función nueva) y con
`test_validaciones_funcion.py` (14), `test_asistente_tramites_v2.py` (8),
`test_asistente_tramites_api.py`, `test_tramites.py`, `test_modales.py` y
`test_alcance_seccional_pantalla.py`.

## Un calculado con condición muestra Sí / No y nunca frena (2026-10-18, Admin 0.61.02, Trabajador 0.46.03)

SDN probó en el banco de pruebas un campo **calculado** con la fórmula
`sistema.edad > 1` y vio que "pasaba todo": con `> 1000000` o con `<`
también daba "Listo para enviar". Dos cosas distintas:

- **Por diseño**: un calculado MUESTRA el resultado de su fórmula, no
  valida. Nunca frena el envío. Para frenar por una condición hay que usar
  una **validación del campo** o un **requisito para iniciar** (p. ej.
  "en el padrón" → "Años cumplidos" → mayor que 18, o la fórmula
  `sistema.edad >= 18`). La fila de un calculado ahora lo dice en su línea
  de ayuda.
- **Bug real**: `_evaluar_funcion` devuelve `pasa=False` cuando una fórmula
  da un booleano falso (es el camino de las validaciones), y
  `evaluar_envio`, `validar_campo_en_vivo` y `requisitos_al_abrir` tomaban
  ese `pasa` para decidir si había resultado: con `sistema.edad > 1000000`
  el campo quedaba **vacío** y salía el aviso "no se pudo calcular (no
  cumple la condición)". Ahora el calculado muestra `_texto_resultado`
  siempre que haya resultado ("No" para un falso) y el aviso queda solo
  para cuando falta un dato (`resultado is None`). Test:
  `test_un_calculado_con_condicion_muestra_si_o_no_y_nunca_frena`.

## Ingreso y validación: dos cosas separadas en cada campo de Trámites (2026-10-18, Admin 0.62.01, Trabajador 0.47.01, Plataforma 0.52.02)

SDN encontró el constructor difícil de leer para alguien que no lo conoce y
lo definió así: un campo **se completa** de una de tres maneras (lo carga
el afiliado a mano, se **extrae** de una función directa como "traeme la
edad", o se **calcula** como "la antigüedad por cinco") y, aparte, **se
valida** o no (contra un valor fijo, un rango, otro campo, el resultado de
otra función, una fórmula). El único chequeo del ingreso es el intrínseco
(no se cargó, no se pudo recuperar); todo lo de contenido va en la
validación. Nombres normalizados: `Extraer X`, `Calcular X`, `Validar X`, y
los datos del sistema como `Sistema.Afiliado.Edad`. Cuatro decisiones más,
tomadas con opciones: alcance **pantalla y nombres, mismo modelo guardado**;
lo extraído o calculado es **propuesto y el afiliado lo puede corregir**; la
consistencia entre campos pasa a ser «Validar contra otro campo» y los
requisitos quedan aparte como «Validar antes de abrir». Y una regla más,
de SDN sobre la marcha: **al tocar un dato propuesto la app avisa que está
registrado**; si es un dato propio de la persona el cambio se actualiza en
su perfil, si es del sindicato o un cálculo queda anotado en el trámite
para quien lo evalúa, y el trámite sigue.

**Motor (`validaciones_tramite.py`).**
- `sistema.afiliado.<dato>` es el nombre completo (`FAMILIA_SISTEMA`,
  `nombre_dato`); `_ev` lo resuelve al mismo diccionario que `sistema.<dato>`,
  que sigue valiendo en lo guardado, y `_a_python` pasa los nombres con
  punto a minúsculas fuera de comillas (`Sistema.Afiliado.Edad` vale). El
  catálogo trae `nombre`, `propio` y `familia`; la ayuda, el prompt de la
  IA y las dos pantallas lo usan.
- El ingreso de un calculado es la validación de fuente `funcion` marcada
  **`ingreso`** (`funcion_saneada(calculado=True)` la marca;
  `validaciones_saneadas` la pone primera). Lo guardado antes tenía una sola
  función sin operador: `ingreso_de` la toma como ingreso. `validaciones_de`
  devuelve el resto. Un calculado ahora **puede tener validaciones**: una
  fija infiere el tipo del límite (`_tipo_inferido`: número, fecha u
  hoy±N, texto) porque el campo no declara tipo; las de función van como en
  cualquier campo.
- `evaluar_envio` en dos pasadas: primero los ingresos (lo propuesto, y si
  el afiliado escribió otra cosa vale lo suyo: `calculados` lleva el valor
  FINAL, `corregidos` la lista de lo cambiado con `dato` y `propio`, y la
  advertencia dice "el afiliado corrigió el dato: puso «41»; el sistema
  tenía «40». Revisarlo al evaluar / Se actualizó en su perfil"); una fecha
  de nacimiento corregida que no sea ISO frena. Después, con los valores
  finales en el namespace, requisitos, funciones, fijas y reglas.
- Un dato sí / no elegido sin operador (un requisito «Tiene credencial
  vigente» a secas) vale "tiene que ser sí": antes se descartaba en
  silencio al guardar y el requisito desaparecía.
- `descripcion_ingreso(campo)` → `{modo, dato, propio, rotulo}`, lo que la
  app del afiliado necesita para avisar. `DATOS_PROPIOS` = fecha de
  nacimiento, provincia, localidad: lo que la persona edita en su perfil.

**Servidor.** `/api/tramite` ya no ignora el valor de un calculado: lo
lleva a `evaluar_envio` y, por cada corregido propio, llama a
`db.actualizar_dato_personal` (la fecha directa; provincia o localidad
rearmando el bloque de domicilio con `geo.campos_para_guardar` y `sin_geo`,
porque el globo ya no vale). `/api/tramites/tipos` suma `ingreso` a cada
campo extraído o calculado.

**Constructor (`templates/admin.html`).** "Calculado" dejó de ser un tipo
del desplegable. Cada campo tiene dos bloques: **INGRESO** con tres radios
(Lo carga el afiliado / Extraer un dato / Calcular con una fórmula;
`htmlIngresoCampo`, `cambiarIngresoTramite` guarda el tipo manual en
`_tipo_manual` para volver) y la fila de ingreso (`htmlFuncionRow` en modo
`extraer`, que ofrece solo datos y columnas, o `calcular`, solo la fórmula)
con la ayuda que dice qué pasa si el afiliado lo corrige; y **VALIDACIÓN**
con un menú «+ Validar…» (un valor, un rango —dos fijas—, otro campo, un
dato del afiliado o una lista, una fórmula) y las filas "Validar que sea…",
"Validar contra otro campo:" (las reglas de consistencia, `htmlReglasDeCampo`,
se dibujan adentro del campo restringido y se siguen guardando por orden) y
las de función. Sin filas: "Sin validación: el dato se toma como está". La
sección "Consistencia al enviar" se fue; "Requisitos para iniciar" es
«Validar antes de abrir» con rótulo "Antes de abrir". El banco de pruebas
deja escribir encima de un extraído para probar la corrección. El
constructor de empresa conserva su sección de consistencia (D7).

**App del afiliado (`templates/trabajador.html`).** El campo extraído o
calculado ya no es de solo lectura: se precarga (`data-propuesto`), se ve
en violeta claro, y al enfocarlo aparece la nota: "Este dato está registrado
en tu perfil. Si lo cambiás acá, se actualiza en el sistema" para los
propios; "Este dato lo tiene registrado el sindicato / Este valor lo
calcula el sistema. Si lo cambiás, queda anotado en el trámite para que lo
revisen" para el resto. Un recálculo en vivo no pisa lo que la persona ya
corrigió (`data-editado`). El valor viaja al enviar.

**Asistente.** Rótulos del detalle: Aclaración / Validar / Validar con
fórmula / Función a desarrollar; catálogo y sugerencias con
`sistema.afiliado.…`.

**Verificado** con dos robots Playwright contra la app local: el
constructor arma extraer (propio y del sindicato), calcular, un valor, un
rango, contra otro campo y antes de abrir, prueba con un afiliado real
(corrige la edad a 70 y la validación "hasta 60" frena con el aviso de
corrección), guarda y reabre con los modos reconocidos; y la app del
afiliado muestra los propuestos, las dos notas, envía con la edad corregida
(queda la advertencia) y con la fecha de nacimiento corregida (se actualiza
en `CuentaTrabajador`). Tests: `test_validaciones_funcion.py` (16, con
`test_ingreso_y_validacion_de_un_campo_extraido_o_calculado`),
`test_tramites.py`, `test_tramites_en_vivo.py`, `test_asistente_tramites*.py`,
`test_alcance_seccional_pantalla.py`, `test_modales.py` y el robot e2e del
asistente.

## El banco de pruebas no inventa correcciones, y cada campo es una tarjeta (2026-10-18, Admin 0.62.02)

Dos observaciones de SDN al probar el constructor nuevo:

- **"El afiliado corrigió el dato" cuando el que cambió las condiciones fue
  el admin.** El banco de pruebas dejaba en el input de un extraído el valor
  del "Probar" anterior y lo mandaba como corrección en el siguiente. Ahora
  lo propuesto se guarda aparte (`propuestosPruebaTramite`, `data-propuesto`
  en el input) y solo viaja lo que el admin escribe ENCIMA de eso; cambiar
  el ingreso del campo (`cambiarIngresoTramite`, cualquier cambio en la fila
  de ingreso) olvida lo probado. Robot: tres pruebas seguidas cambiando el
  dato dan cero avisos; escribir 999 encima da uno.
- **Delimitar y marcar.** Cada campo pasó a ser una tarjeta con filo de 5px
  del primario de la marca, fondo blanco y sombra corta (se fue el lomo
  punteado y el lavado alternado); adentro, los bloques INGRESO (filo
  violeta, rótulo sólido violeta) y VALIDACIÓN (filo y rótulo del primario)
  con fondo propio; «Validar antes de abrir» con el mismo marco; el menú
  «+ Validar…» en el primario con borde punteado. Todas las ayudas del
  constructor (`.ct-fn-ayuda`, los `muted` de la sub-pestaña, los vacíos)
  van en 11px itálica gris, con el código derecho.

## El campo del constructor como un onboarding de tres pasos (2026-10-18, Admin 0.62.03)

SDN vio los bloques de la vuelta anterior "demasiado aislados" y pidió un
solo bloque por campo, paso a paso como un onboarding, con la aclaración al
costado de cada dato y marcando qué es obligatorio y qué opcional. Cada
campo es ahora una tarjeta con una **cabecera** (orden, etiqueta en
condensada, tipo como chip, subir / bajar / quitar) y **tres pasos**
numerados en un círculo del primario: **1 El dato** (obligatorio: etiqueta,
tipo, ancho, obligatorio para el afiliado y solo los controles que aplican
al tipo: longitudes para texto, decimales para número, opciones para las
listas, tipos para archivo), **2 Ingreso** (obligatorio: los tres radios y,
si extrae o calcula, la fila de ingreso) y **3 Validación** (opcional: el
menú «+ Validar…» y las filas). Cada paso lleva a la derecha su
**aclaración en 10,5px itálica** (`.ct-paso-nota`): la del ingreso es la
misma ayuda que la fila mostraba abajo (`ayudaDeIngreso`, qué devuelve,
cómo se compara, el ejemplo y "Ver todos"), ahora al costado; en teléfono
baja debajo. `renderCamposTramite` arma la tarjeta; `htmlValidacionesPiezas`
devuelve filas y menú (el constructor de empresa sigue con su envoltorio
`htmlValidacionesCampo`); `htmlFuncionRow(..., sinAyuda)` omite la ayuda
inline cuando va al costado. Los selectores de los robots pasaron de
`.ct-bloque.valid` a `.ct-paso.valid`.

## El constructor como formulario guía, con la ayuda a pedido (2026-10-18, Admin 0.63.01)

SDN: "es desproporcionada la cantidad de texto de ayuda; no lo quiero ver
por default; poné solo los datos necesarios, las explicaciones solo si se
presiona; un diseño más profesional del formulario guía, con la skill de
Emil Kowalski". Lo que cambió en `templates/admin.html`:

- **Cuatro pasos con riel** (`.ct-guia`, `.ct-pasog`): 1 El trámite (título,
  código), 2 Quién lo recibe (área por defecto, quién lo ve, permitir pase,
  mapa por seccional plegado), 3 Los campos (las tarjetas) y 4 Validar
  antes de abrir; cada uno con su número en un círculo del primario, el
  nombre en condensada, obligatorio / opcional y un «?». La vista del
  afiliado queda a la derecha, fija, para los cuatro. Los seis párrafos
  `muted` que SDN pegó desaparecieron de la vista; el pie "Las fórmulas
  nombran…" es ahora un enlace corto, "Datos y funciones, con ejemplos".
- **El «?»** (`.ct-help`, `data-ayuda` con HTML propio escapado por
  `escAttr`; `helpBtn()` lo arma): un solo globo `#ct-tip` delegado en
  `document`, porque los constructores se redibujan con `innerHTML`. Al
  pasar el mouse aparece a los 150 ms y, si se recorre el siguiente dentro
  de los 600 ms, al instante (Emil Kowalski: la espera es para el primero);
  escala desde `.97` con `--mov-rapido` y `--ease-salida`, con el origen en
  el disparador y flip hacia arriba si no entra abajo; un clic lo deja
  fijo (para tocar "Ver todos") y Escape o un clic afuera lo cierra; el
  foco del teclado también lo abre. Se agregó a la lista de excepciones de
  la regla global de botones (condensada mayúscula), como `.ct-fn-mas`.
- **En la tarjeta del campo**, la columna de aclaraciones se fue: cada paso
  lleva su «?» en la cabecera, y la fila de ingreso o de validación por
  función lleva el suyo con lo específico del dato elegido (qué devuelve,
  cómo se compara, ejemplo, "Ver todos"). `htmlAyudaElegido` devuelve el
  HTML pelado y `htmlFuncionRow` lo envuelve en `helpBtn`.
- Un tropiezo que atrapó el robot: al reemplazar el bloque de CSS de los
  pasos se fue con él el de las filas de validación (`.ct-vrow`,
  `.ct-sello-sw`, `.ct-fuente`): "Bloquea / Avisa" quedó como texto plano
  en la primera captura. Se restauró desde `main`. Y el «?» salía como un
  círculo rojo lleno sin signo: la regla global de botones le pisaba el
  fondo; de ahí la excepción.
- De paso, el texto vacío del teléfono ("Agregá campos para ver la vista
  previa") ocupaba una sola columna de la grilla de 12 y salía una palabra
  por línea: ahora cruza toda la grilla.

Robots: el del constructor completo más uno del globo (oculto por default,
hover lo muestra y lo esconde, clic lo fija, Escape lo cierra; cero textos
`muted` de ayuda visibles salvo los dos estados vacíos).

## La skill Impeccable, instalada para la revisión de diseño (2026-10-19)

SDN pidió "la skill de diseño impecable" disponible para todo el proyecto,
porque desde el 2026-10-20 se revisa y mejora el diseño de toda la plataforma
paso a paso, respetando los colores de marca. Es **Impeccable** de Paul Bakaus
(https://github.com/pbakaus/impeccable, impeccable.style, Apache 2.0, v4.6.0):
nació de la `frontend-design` de Anthropic y suma 24 comandos con un
vocabulario compartido (`critique`, `audit`, `polish`, `typeset`, `layout`,
`colorize`, `animate`, `clarify`, `distill`, `bolder`, `quieter`, `harden`,
`onboard`, `adapt`, `optimize`...), cuatro subagentes y un detector de 61
reglas de anti-patrones (Inter para todo, degradés violeta-azul, tarjetas
dentro de tarjetas, texto gris sobre color).

Se instaló como las otras dos skills de terceros: copia textual de lo que el
repo distribuye para Claude Code (`.claude/skills/impeccable/` y
`.claude/agents/impeccable-*.md`), fijada al commit `0665bd8` con SHA-256 en
`ORIGEN.md`, leída antes de instalarla (SKILL.md, los cuatro subagentes y
`craft-floor.md` enteros; las 42 referencias recorridas buscando cualquier
instrucción que no fuera de diseño: no hay). Lo que se dejó afuera, con el
porqué en la ficha: los **hooks del detector** (corren un binario que el
lanzador baja de GitHub Releases en el primer uso; en la nube no persiste y
no siempre se puede ejecutar, y la skill prevé seguir sin él), y el **modo
`live`** (servidor local más CSP ensanchada: la CSP es una decisión de XSK y
no se abre para una herramienta de diseño). Quien quiera el detector en su PC
lo prende con `/impeccable hooks on`, que escribe en `settings.local.json`,
ahora en `.gitignore` junto con lo que dejan el detector y el modo live.

El orden entre las tres skills de diseño queda escrito en `ORIGEN.md` y en
CLAUDE.md: manda `diseno-mi-trabajo`. Dos choques conocidos desde el primer
día, porque el `craft-floor` de Impeccable los lista entre lo que "rechaza":
el kicker arriba del título (el esquema "Hilo" lo lleva en acento) y los
números de sección (el formulario guía del constructor numera sus pasos).
Los dos se quedan. Y la tipografía no se cambia por sindicato ni se buscan
fuentes "con carácter": es la de la skill del proyecto.

`PRODUCT.md` y `DESIGN.md`, los dos archivos con los que Impeccable guarda el
contexto del producto y el sistema visual, no se escribieron: son el primer
paso de la revisión (`/impeccable init` entrevista; `/impeccable document`
lee el sistema del código), no de la instalación.

## El constructor como hoja de trabajo, con borrador (2026-10-19, Admin 0.64.01)

Primer bloque de la revisión de diseño con Impeccable. Se armaron tres
direcciones para el constructor de formularios de Trámites en un lienzo de
diseño (https://claude.ai/artifact/39fiNwNrpcyDXpGaQHqNnn): A «Hoja de
trabajo» (densa, riel de pasos + filas de campos + vista fija), B «Guía de a
un paso» (un paso por pantalla) y C «El formulario como lo ve el afiliado»
(el lienzo es el formulario, inspector al costado). SDN eligió la **A**, "la
más clara aunque sea densa", con el fondo cuadriculado suave de la C detrás
del área de construcción, y pidió poder **guardar un borrador**.

Lo construido sobre `templates/admin.html` (sección `tramite-sub-tipos`):

- **Tres columnas**: el riel (`#tt-riel`, `.ct-riel-paso`) con los cuatro
  pasos y su estado, que `actualizarRielTramite()` recalcula con cada
  cambio del formulario (hecho en verde cuando el paso tiene lo
  obligatorio, actual en blanco el primero que falta, y debajo el estado
  "Nuevo / Borrador / Publicado · sin guardar"); el **área de construcción**
  (`.ct-area`, retícula de 24 px con el primario al 6%) con la hoja blanca
  adentro; y la vista del afiliado de siempre, fija. La hoja se sale del
  ancho del panel (`.ct-ancho`: `min(1232px, 100vw - 44px)` centrado),
  porque tres columnas no entran en los 956 px del `.wrap`; en teléfono
  vuelve a una columna y el riel deja de ser fijo.
- **Los campos como filas de una tabla** (`.ct-tabla`, `.ct-fila`): orden,
  etiqueta, tipo, ingreso y validación como chips, subir y quitar. **Un solo
  campo abierto a la vez** (`campoAbiertoTramite`): al tocar una fila se
  despliega debajo el editor (`.ct-editor`) con los tres pasos de siempre
  (El dato, Ingreso, Validación) como rótulo a la izquierda y controles a la
  derecha; el contenido de cada paso es el mismo código de antes
  (`editorDe`), solo cambió el marco. Agregar un campo lo abre y pone el
  foco en la etiqueta; escribir la etiqueta actualiza la fila sin
  re-dibujar (se perdería el foco); mover, quitar y arrastrar conservan
  cuál está abierto.
- **Borrador** (`TipoTramite.borrador`, migración `c7e9a1d3f5b2`): el botón
  "Guardar borrador" del riel manda `accion=borrador` y el servidor guarda
  sin exigir campos ni área, **conserva los campos sin etiqueta**
  (`_campos_tramite_validos(..., borrador=True)`) y deja el tipo inactivo
  con la marca. Es una marca aparte de `activo`: un formulario publicado y
  apagado a propósito no es un borrador. La tabla lo lista como
  **borrador** (ámbar); "Editar" abre "Terminar el borrador" con el botón
  primario "Publicar", que exige todo como el alta de siempre y saca la
  marca. El afiliado nunca lo ve (`solo_activos`). Volver a guardar como
  borrador uno publicado lo saca de la vista. `required` del área se
  suspende solo para ese botón. Tests: `test_tramites_borrador.py` (6).

Lo que quedó pendiente a propósito: las tablas "Mapa por seccional" y
"Tipos cargados" desbordan en teléfono como antes (no son de este bloque);
y los mockups de Noticias, Notificaciones y Beneficios con la misma hoja de
trabajo (segunda fila del lienzo) esperan la decisión de SDN para
construirse.

## La tira de pestañas como en la hoja de trabajo (2026-10-19, Admin 0.64.02, Plataforma 0.52.03)

SDN vio el constructor nuevo y pidió adoptar también **el menú superior tal
como lo dibujó el mockup A**: pastillas de texto solo, en una fila, sin
íconos, con la activa en blanco sobre la barra oscura. Hasta ahora cada
pestaña era una baldosa de ícono más texto chico (10,5 px) con la activa en
acento. Cambio solo de CSS en `templates/admin.html` (`.tab-btn`) y en
`templates/plataforma.html` (`.ptab`), que comparten el mismo cromo: los SVG
de los íconos siguen en el HTML (`display:none`) porque la portada los usa;
la tira queda en 47 px de alto contra 60; el acento vuelve a ser solo de las
acciones. En teléfono sigue siendo una fila deslizable. Las sub-pestañas no
cambiaron: ya eran pastillas redondas con la activa en el color de apoyo,
como en el mockup.

## Noticias, Beneficios y Notificaciones como hoja de trabajo (2026-10-19, Admin 0.65.01)

Tercer bloque de la revisión de diseño: SDN pidió "el formato completo" de
la hoja de trabajo A también en las tres pantallas de publicación, que el
lienzo ya mostraba en su segunda fila. Las tres comparten ahora el mismo
cromo que el constructor de Trámites, con las MISMAS clases (`.ct-layout`,
`.ct-riel`, `.ct-area`, `.ct-pasog`, `.ct-guardar`, `.ct-ancho`): nada se
duplicó en CSS.

- **Tres pasos por pantalla**, con lo obligatorio y lo opcional separado:
  Noticias = La noticia (título, bajada, texto) / Cuándo y a quién
  (vigencia, destino) / Imágenes y formulario; Beneficios = El beneficio
  (rubro, descripción, link) / Cuándo y a quién / Imagen y formulario;
  Notificaciones = El mensaje (remitente, texto) / A quién le llega
  (criterio y valores) / Adjunto y formulario. Los campos son los de antes,
  reagrupados; las explicaciones que estaban como `muted` a la vista pasaron
  al «?» de cada paso (regla del 2026-10-18).
- **El riel** (`pintarRiel` + `rielNoticia` / `rielBeneficio` /
  `rielNotificacion`) resume lo cargado en cada paso (título, "20/10 al
  31/10/2026 · todas las seccionales", "Por CUIL · 3", "con adjunto · sin
  formulario"), marca hecho / actual, y dice el estado: Nueva o Editando
  (con la fecha de carga) y "sin guardar" desde que se toca algo. En
  Notificaciones el riel lleva "Vista previa" y la aclaración de que se
  envía al confirmar y no se edita después; el recuadro de la vista previa
  y "Confirmar y enviar" quedaron en la barra de guardado de la hoja.
- **El riel va sobre la franja de marca**, así que se separa por luz: hoja
  blanca con la misma sombra que la hoja central (antes el texto del primer
  paso quedaba en tinta sobre el degradé oscuro). El rótulo "Vista del
  afiliado" pasa a blanco arriba de 760 px por lo mismo. Vale también para
  el constructor de Trámites.
- **Las tablas de cargadas dicen el estado**: vigente / próxima / vencida
  para noticias y beneficios, calculado en la plantilla contra `hoy`
  (`fechas.hoy_texto()`, nuevo en el contexto de `/admin`). En teléfono las
  tablas de todos los paneles se desplazan de costado en vez de ensanchar
  la página.
- Lo que el lienzo dibujaba y NO se construyó, a propósito: "Guardar como
  borrador" en las tres (necesita una columna y migración por tabla, y SDN
  lo pidió solo para el constructor) y el conteo de a cuántos afiliados les
  llega una notificación antes de la vista previa (sigue en la vista
  previa). La vista del afiliado de la derecha es la de siempre.

Verificado con `test_noticias.py`, `test_beneficios.py`,
`test_notificaciones.py`, `test_alcance_seccional_pantalla.py` y
`test_modales.py`, y con un robot en el navegador sobre las tres pantallas
(riel que sigue al formulario, edición desde la tabla, 1400 y 390 px).

## La demo, copia de Pruebas (2026-10-23)

Pedido de SDN: que Demo y Pruebas queden idénticas, incluidos datos y usuarios.
La demo estaba congelada desde el 2026-09-23 (Trabajador 0.40.01) y `main` le
llevaba 316 commits y 14 migraciones. SDN confirmó que la demo no tenía nada
propio, así que se reemplazó su base entera en vez de migrarla.

**Por qué con un Job de Render.** Desde un contenedor en la nube no hay red al
puerto de Postgres (lo mismo que con `regularizar_cuit.py` el 2026-10-10). La
API de Render sí responde, y un Job corre dentro del servicio con su base y sus
variables. La imagen trae `pg_dump`/`pg_restore` 18.6, igual que los dos
servidores, así que no hizo falta ningún script nuevo en el repo. El Job corrió
en el servicio de la DEMO con la URL interna de Pruebas en una variable
temporal (`ORIGEN_DATABASE_URL`, borrada al terminar) y con guardas: `ENTORNO`
tiene que ser `demo`, el origen tiene que decir "pruebas" y el destino no.

**Orden.** 0) respaldo: `pg_dump` de la demo restaurado en una base nueva del
mismo servidor (`mitrabajo_db_respaldo_20261023`), con conteo tabla por tabla
igual a la original antes de seguir; 1) `pg_dump -Fc` de Pruebas, sin
`pg_stat_statements` (su dueño es `postgres` y el usuario de la demo no la
puede crear); 2) `pg_restore --clean --if-exists --single-transaction
--exit-on-error` sobre la demo: o entra todo o no cambia nada; 3) TRUNCATE de
lo que es propio de Pruebas: imágenes de diagnóstico del enmascarado,
suscripciones push (atadas al dominio y a las claves VAPID de cada entorno),
reglas y bitácora de planes de Render, códigos de verificación y tests de
carga; 4) conteo de las 71 tablas en los dos lados: iguales salvo esas seis.
Recién después se promovió el código (PR #154 `main → demo`, porque el push
directo a `demo` está cerrado para las sesiones en la nube). El Pre-Deploy no
tuvo nada que migrar: la base ya estaba en `c7e9a1d3f5b2`. En los minutos que
hubo entre los dos pasos, el código viejo corrió sobre el esquema nuevo sin
nadie usándolo; `/healthz`, `/api/version` e `/ingresar` respondieron 200.

**Configuración.** En la demo se sumó `ENMASCARADO=activo` (como Pruebas) y se
sacó `DB_PATH`, que ya no lee nadie (era del SQLite). Siguen distintas a
propósito: `ENTORNO`, `DATABASE_URL`, `SESSION_SECRET` (se cortan las sesiones
abiertas), las de observabilidad, `RENDER_API_KEY` y
`ENMASCARADO_GUARDAR_IMAGENES` (solo Pruebas), y VAPID (solo la demo).

**Verificado.** `/api/version` igual en los dos entornos; `/healthz` y
`/readyz` en 200; `/entornos` y la v2 del Panel en 404 en la demo; los mismos
logins dan el mismo resultado en los dos. Lo que queda abierto: el tag
`demo-2026-10-23-v0.47.01` hay que pushearlo desde la PC (desde la nube se
rechaza); H-0019 sigue abierto (detalle en el registro privado) y ahora la
demo comparte las claves de Pruebas; y hay que borrar el respaldo cuando ya no
haga falta.

### Recarga de la demo en los dos entornos (2026-10-23, misma tarde)

Pedido de SDN, después de la copia: borrar el sindicato de prueba y cargar la
demo. Decisiones de SDN: "Sindicato de Pruebas -- Carga" se borra **solo en la
Demo** (en Pruebas lo usan los tests de carga), la demo se recarga en los dos
entornos y la UOM vuelve con su lote; también se borra la gastronómica vieja
("Union de Trabajadores Gastronomico y Hoteleros"), porque `cargar_demo.py`
crea "Federación Gastronómica" y busca por nombre para limpiar.

**Por qué no alcanzaba con correr `cargar_demo.py`.** La clave del panel vive
en `CuentaPanel` (una por CUIL) y el alta nunca pisa la que ya existe
(`db._mover_clave_a_la_cuenta`). Con la cuenta de 20111111120 viva, la demo se
recargaba pero `uom-demo` seguía sin entrar. Antes de cargar se borraron, junto
con los sindicatos, las cuentas de persona, del panel y de empresa que solo
existían por ellos (las que no aparecen en ningún otro sindicato). Los CUIL de
la demo se verificaron con `cuit.py` (los 19 cumplen el módulo 11); los del
lote y las encuestas sintéticas no lo cumplen a propósito, pero esos scripts
escriben directo en la base y el login los busca tal cual.

**Corrida.** Un Job de Render por entorno: respaldo en una base aparte del
mismo servidor (`<base>_respaldo_20261023b`, con conteo tabla por tabla
igual), limpieza, `cargar_demo.py`, `cargar_lote_sindicato.py --sindicato
"Obrera Metal"` y verificación de claves. Antes, un ensayo completo en una
base local descartable. La primera corrida en la Demo falló en la limpieza
sin tocar nada (todo iba en una transacción): un `IN` con más de 65.535 ids de
`accesolog` lo rechaza el protocolo de Postgres. Se pasó a borrar por tandas
de 20.000, y se llevó el mismo arreglo a `cargar_demo.borrar_sindicato_completo`,
que tenía el mismo límite. Los dos entornos quedaron con los mismos ids y los
mismos conteos (UOM 8: 206 trabajadores, 5.000 recibos, 2.000 trámites;
Federación Gastronómica 9), y por HTTP entran los cinco accesos del panel
probados y un trabajador del lote, en los dos.

**Queda**: `cargar_demo.py` sigue sin restablecer la clave de un usuario de la
demo cuya cuenta del panel ya existe; si se vuelve a correr sobre una base con
esas cuentas, hay que limpiarlas antes (como se hizo acá).

## Dos modelos de diseño que se cambian a gusto (2026-10-23)

Cierre del concurso de diseño de diez rondas (mockups de la última en
https://claude.ai/artifact/3ERPpzHPvQXFjcaxRtu6ps). SDN eligió dos modelos y
pidió que cada persona pueda pasar de uno a otro: `laguna` (el 162, por
defecto: la portada en verde agua, turquesa y azul y el resto blanco y liviano)
y `noticiero` (el 147: papel claro, tinta índigo y un solo color vivo, como un
diario). El plan, con sus decisiones D1 a D7, está en `PLAN_TEMAS.md`.

**Por qué la elección vive en la cuenta y no en el navegador.** Un afiliado
entra desde el teléfono y desde la PC del trabajo; si la elección viviera en
`localStorage`, cambiarla en un aparato no se vería en el otro, y una cookie
nueva sería un rol más que listar en `COOKIES_POR_ROL`. Por eso
`CuentaTrabajador.tema` y `CuentaPanel.tema`, vacío = vale el del sindicato. La
**paleta** (colores de Colm3na o del sindicato) no la elige cada persona: es
identidad del gremio, como el logo.

**Por qué una hoja por modelo y por pantalla.** Cada modelo se tenía que
mantener fiel a su mockup (pedido de SDN), así que no hay una capa común que
los dos "configuren": `static/temas/<modelo>-<pantalla>.css`, con todo selector
bajo `html[data-tema="<modelo>"]`, cargada después de los estilos de la
plantilla y solo si el archivo existe (el sello de `sello_static` sale vacío
cuando no está). Así un modelo sin hoja para una pantalla se ve como antes, y
borrar un modelo es borrar sus archivos. Lo que vale para los dos (pautas de
SDN: Inicio fuera de la portada y Salir flotando junto a Inicio, la última
noticia como nota de tapa, la portada sin diferencias ni faltantes, el orden de
los accesos, el riel lateral del panel, importes con `peso()`) se hizo en las
plantillas, no en las hojas.

**La paleta del sindicato sale de sus cuatro colores con `color-mix(in
oklab, …)`**, siguiendo la tabla de correspondencias de cada mockup
(`.p162m.pg`, `.p147e.pg`). Los colores de un gremio no siempre se leen bien en
los lugares donde el modelo pone texto, y probarlo a ojo con tres gremios no
alcanza: `temas.prueba_de_lectura` calcula el contraste WCAG de las cinco
combinaciones que usan los modelos (blanco sobre base y sobre primario, acento
sobre claro, acento sobre la base como texto grande y texto sobre un botón de
acento) y devuelve un aviso por cada una que no llega. **Avisa, no bloquea**:
las hojas ya corrigen el tono donde hace falta, y el gremio tiene que poder
elegir sus colores aunque no sean ideales. La misma prueba la ven el Super
Admin en Apariencia y plataforma en la ficha del sindicato. Los tres gremios de
la demo tienen al menos un aviso, sobre todo el acento oscuro de la
Gastronómica sobre su base.

**Las fotos se normalizan al subirlas, y el color lo pone el modelo.** SDN
pidió que una foto nueva no rompa los efectos difusos y luminosos de la
portada. Si cada foto llegara con su color y su luz, una sacada al mediodía y
otra de noche quedarían una quemada y la otra apagada debajo del mismo velo.
`fotos_tema.normalizar` la pasa a gris, recorta el 2% de cada punta del
histograma, lleva el brillo medio a 0,46 con una corrección gamma (hasta cuatro
pasadas: con un histograma muy partido, una sola no alcanza) y acota el lado
largo a 1.600 px en webp. Los tests usan una imagen con tonos continuos
(degradé más ruido) porque con una imagen de dos tonos la gamma no tiene de
dónde agarrarse. El webp no tiene modo gris: se guarda RGB con los tres canales
iguales, y el test admite una diferencia de hasta 6 niveles por la compresión.

**Lo que costó.** Los logos de Colm3na tienen el nombre al revés de lo que uno
supone: `colm3na-claro.png` es el que va SOBRE FONDO CLARO (dorado oscuro) y
`colm3na-oscuro.png` el que va sobre fondo oscuro. En el panel de Noticiero,
que es claro donde Laguna es oscuro, el logo se cambia con `content:url(...)`
sobre el `<img>`, el mismo truco que usa la hoja de la portada; en Firefox eso
puede no aplicar y se vería el logo para fondo oscuro sobre el papel. Las rutas
nuevas pidieron sumar sus excepciones a los tests que clasifican rutas
(`test_areas_rutas`, `test_rutas_sin_sesion`) y las columnas JSON nuevas a las
excluidas de `regularizar_cuit.py`, que no tienen CUIL adentro.

**Fuentes.** Manrope (Laguna), Anton y Archivo (Noticiero), vendoreadas en
`static/fonts/` con sus licencias OFL en `static/fonts/licencias/`. Barlow
Condensed solo tiene vendoreado el peso 700, así que el riel de Noticiero sale
en negrita.

### Bloque 7: la paleta del sindicato, corregida en un solo lugar (2026-10-23)

Hasta acá cada pantalla corregía los colores del gremio a su manera: el panel
con una luminancia calculada en Jinja, la app del afiliado con otra, y las
portadas con `oklch(from …)`, que un navegador sin color relativo ignora. Y
ninguna garantizaba el contraste: solo elegía entre dos opciones. Ahora
`temas.paleta_legible` corre cada color hacia el blanco o el negro, de a 4%,
lo justo para llegar a 4,5:1 contra lo que tiene detrás, conservando el tono.
Las plantillas lo vuelcan como variables `--marca-*` (o `--gremio-*` en la app
del afiliado) y la prueba de lectura muestra el original y el corregido.

**Cómo se midió.** Un auditor con Playwright recorre las cuatro pantallas y
todas sus pestañas (52 vistas, unos 5.200 textos) y calcula el contraste de
cada texto contra su fondo real, incluidas las paradas de los degradés. Con
los gremios de la demo ya casi no había problemas (6 textos, un gris de la
vista previa del panel que no dependía de la marca). Con una paleta adversaria
(primario celeste claro, acento amarillo, base apenas oscura) había 98 textos
ilegibles en Laguna (blanco sobre el primario) y 332 en Noticiero (las tintas
secundarias, que mezclan la base con el papel). Después: 0 y 0. Dos cosas que
aparecieron al medir: la base de Noticiero necesita ser más oscura que lo
que pide el alta, porque sus textos secundarios la mezclan con el papel
(`base_tinta`, 12:1 contra el papel), y el primario se mide contra el papel y
no contra el blanco, porque Noticiero escribe en marfil sobre él.

**El arreglo de paso.** En Plataforma 0.54.01 el código de la prueba de
lectura quedó dentro de `<script src="modales.js">`, y el navegador ignora lo
que va adentro de un script con `src`: `probarLectura()` no existía y
"Editar" sindicato se cortaba antes de llenar el formulario. Un test recorre
ahora todas las plantillas buscando ese error.

## Proporciones de las cuatro pantallas (2026-10-23)

SDN, mirando Pruebas en escritorio: «los logos siguen diminutos y la foto
chica en desktop; corregí todo y revisá página por página, teléfono y
escritorio». Se revisaron las cuatro pantallas, las seis pestañas de la app y
las dieciséis secciones del panel, en 390 y 1440 px (las portadas también en
1920), en los dos modelos y con las dos paletas.

**Los logos no eran chicos por la caja.** En Pruebas la UOM no tiene logo
cargado (se ve el nombre en texto, de 17 px) y los que sí tienen traen mucho
margen transparente: uno de 219×148 tiene el dibujo en 42 px de alto, así que
en una caja de 64 px se veía como un sello de 18. Agrandar la caja no lo
arregla para todos; recortar el archivo, sí. `logos.py` recorta el margen
(por el canal alfa, o por un fondo liso si las cuatro esquinas son del mismo
color) con un 3% de aire, y acota a 1.200 px el lado largo (el de Colm3na
medía 8.854). Lo hace al SERVIR (`/logo/{id}` y los dos de plataforma), con
memoria por proceso y el largo del archivo en la clave, y nunca toca lo
guardado: si el recorte se equivoca, se corrige en un archivo y sale bien
para todos. Un SVG o algo ilegible pasa tal cual.

**Sin logo, el nombre es un logotipo.** Iba de 17 a 36 px según la pantalla.
Ahora mide lo mismo en las cuatro (30 px en Laguna, 36 en Anton en
Noticiero) y en el teléfono baja a dos renglones antes que cortarse.

**La foto.** El velo era parejo y muy oscuro: la foto apenas se adivinaba en
una franja de 250 px. Ahora la portada con foto mide 440 px en escritorio,
la foto queda despejada a la derecha y el velo va detrás del saludo, a la
izquierda, y abajo para fundirse con el cuerpo (en Noticiero, el papel en
lugar del azul). Sin foto, la portada sigue como estaba.

**Lo que se arregló de paso, por pantalla.** Portada: Beneficios pasó a la
columna ancha, debajo de Novedades (la columna quedaba vacía y el riel bajaba
el doble); la tarjeta de Mis recibos perdió el documento de marca de agua, que
se leía como un recuadro cortado. App: en escritorio era la columna del
teléfono (480 px) en medio de la pantalla; pasó a 680, con el encabezado en la
misma grilla que la portada para que el logo no salte. Inicio/Salir: en el
teléfono flotando tapaban "Subir un PDF" apenas se abría la app; ahí van en la
barra del nombre, y en el resto de las pantallas se corren al bajar y vuelven
al subir (`static/flota.js`, uno para las cuatro). Panel: entrando por
`#encuestas` en el teléfono, la tira mostraba las cuatro primeras pestañas y
ninguna marcada; ahora se desliza hasta la elegida. La tilde de «Áreas» se
cortaba (line-height 1 con overflow), la ayuda decía «H» y pasó a «?», y las
cabeceras de tabla subieron de 10,5 a 11,5 px. Encuestas del afiliado, vacía,
no tenía título y mostraba una línea suelta. En Noticiero, la tarjeta «Áreas y
Usuarios» se partía en cuatro renglones por el rótulo «Solo Super Admin» (se
sacó: solo la ve el Super Admin), y el Colm3na de la portada se invertía con
un filtro y quedaba marrón: ahora es la versión para fondo claro.

**Segunda vuelta, la misma noche.** Pruebas daba 502, y 500 al cambiar la
paleta: el recorte de logos decodificaba el de Colm3na (8854×2559, 90 MB en
RGBA) con varias copias y pasaba los 512 MB del servicio. Se reprodujo contra
Pruebas: después de pedir `/logo-plataforma`, `/healthz` daba 502. Ahora
`logos.py` lee el tamaño de la cabecera y no toca lo que pase de 2,5 millones
de píxeles, y recorta de a uno por proceso. SDN además pidió: la foto de
perfil del panel, grande, en el hueco a la derecha del Panel Sindical
(Laguna, 220 px con foto y 132 sin); los grupos de accesos sin título ni
subrayado (sumaban alto y no iban con el diseño; el título queda para el
lector de pantalla); la app del afiliado de vuelta a la columna del teléfono
(la de 680 px se veía peor distribuida), y Colm3na a 30 px en escritorio. La
foto de portada que "no se veía" en La Bancaria no era del diseño: la
biblioteca de Pruebas no tiene ninguna foto disponible para ese sindicato.

## Datos útiles en la portada del afiliado (2026-10-24)

Con las fotos reales cargadas en Pruebas, SDN vio la portada peor en
escritorio: la foto de perfil chica, Colm3na chico, el saludo lejos del
encabezado (la portada medía 440 px fijos y el saludo iba abajo) y un «LB»
arriba del «Hola» (las iniciales del gremio, que Laguna mostraba como
antetítulo). Propuso poner la foto de perfil junto al saludo y una caja con
datos útiles; después pidió que la caja no pase de la altura del saludo y la
seccional: "es un widget, no algo fundamental".

**Qué trae.** La fecha, el clima de la localidad, el próximo feriado y una
efeméride del mundo del trabajo, cada uno en un renglón. El clima sale de
Open-Meteo y los feriados de ArgentinaDatos: públicos, gratis y sin clave.
Las efemérides son una lista propia y corta (`data/efemerides.json`), solo con
fechas comprobadas; la de hoy o la próxima dentro de tres semanas.

**Por qué desde el servidor y después de dibujar.** Como la
geocodificación: la CSP no deja salir al navegador, así se cachea (el clima
media hora por celda de ~10 km, los feriados doce horas) y se controla la
tasa. La portada se dibuja sin esperar; el navegador pide
`/api/portada/datos` después y llena el widget con `textContent`. Lo que no
llega no se muestra y, si no llega nada, el widget no aparece. Una falla se
recuerda cinco minutos, para no golpear un servicio caído en cada portada.

**De dónde sale el lugar del clima.** El domicilio de la persona y, si no lo
cargó, su seccional. Las coordenadas viajan redondeadas a un decimal (unos
10 km): alcanzan para el clima y no señalan un domicilio. Fuera de la
Argentina no se pide.

## Tu día en la portada del afiliado (2026-10-24, Trabajador 0.52.01, Admin 0.70.01)

**Reemplaza a "Datos útiles"** (la sección de arriba): `datos_utiles.py`,
`data/efemerides.json`, `/api/portada/datos` y su test se borraron. El pedido
está en `docs/chat/2026-10-24-pedido-tu-dia.md` y el mockup con su
interpretación, en https://claude.ai/artifact/JS5RUwMtqcpw3Xf3NRJCPx.

**Decisiones de SDN sobre el pedido.**
- **Clima de MET Norway** (api.met.no, Instituto Meteorológico de Noruega) y
  no Open-Meteo: es gratis también para uso comercial, con atribución (CC BY
  4.0, que se ve en la hoja del clima) y un User-Agent que identifique la app.
- **Efemérides sí, feriados no.**
- **Mercados = solo el dólar oficial** del BCRA (estadísticas cambiarias
  v1.0; la v3 está dada de baja), cierre del día hábil anterior. Ni blue, ni
  MEP, ni Merval.
- **El cumpleaños no es un renglón que rota**: el día que cumple, la persona
  ve una animación de ocho segundos, una sola vez en el año, y nunca más.
  La marca es `CuentaTrabajador.cumple_visto` (el año), que se escribe apenas
  se muestra (`POST /api/tu-dia/cumple-visto`) y no al cerrarla: si cierra la
  pestaña a los dos segundos, igual no vuelve. 29 de febrero = 28 en los años
  no bisiestos. Con "reducir movimiento" no hay papelitos.
- **Alertas del SMN**: el lugar existe (`alerta` en la respuesta, chip ámbar
  en las hojas) pero sale siempre `null`. Se enciende cuando haya una fuente
  firme.

**Qué es.** Una franja de una línea: la hora y la fecha de Buenos Aires y el
clima de la localidad van siempre (en escritorio, también el pronóstico de
dos días); al lado rota, de a un ítem, cada rubro que el sindicato prende.
Tocar la línea abre una hoja con el texto entero y la fuente (la del dólar,
con la tabla de los últimos cierres; la del entretenimiento, con las tres
opciones y la respuesta). La rotación se detiene con el mouse encima, con el
foco, con la hoja abierta o con la pestaña oculta. En escritorio va en la
fila del saludo; en el teléfono, debajo de la portada.

**Módulo `tu_dia`, opt-in** (fuera de `MODULOS_INICIALES`), pero la
migración `f6c1a8d3e2b7` lo **prende en los sindicatos que ya existían**, que
venían viendo "Datos útiles": apagarlo de golpe habría sido sacarles algo.
Sin el módulo, `/api/tu-dia` da 403 y la portada no dibuja ni la franja ni
el script.

**La configuración es del Super Admin**, en Apariencia
(`POST /admin/apariencia/tu-dia`, `SECCION_SUPER_ADMIN`):
`Sindicato.tu_dia` guarda rubros, si las efemérides incluyen fechas con
carga política y cada cuántos segundos rota (6, 10 o 15). Vacío =
`tu_dia.POR_DEFECTO` (efemérides, salud, consumidor; sin política; 6 s).
`tu_dia.normalizar_config` descarta lo que no esté en el catálogo.

**Ninguno lo escribe el sindicato** (para eso están las Noticias). El
contenido son seis archivos en `data/tu_dia/` (efemérides 497, una o más
por cada uno de los 366 días; curiosos, ciencia, salud, juego y consumidor,
30 cada uno), escritos por cinco agentes en paralelo con su fuente y marcados
`"revisado": false`. **Lo que quedó en duda va con `"dudosa": true` y no se
muestra nunca** (33 efemérides, 1 de ciencia, 1 de juego, 2 de consumidor);
las efemérides con carga política (`"politica": true`) solo salen si el
sindicato lo eligió. Salud se filtra por mes (`meses`). El ítem del día es
determinista (sha256 de fecha y rubro): todos los afiliados ven lo mismo el
mismo día y recargar no lo cambia. `test_tu_dia.py` controla las reglas del
contenido sobre cada archivo y que las efemérides cubran el año entero.

**Los servicios de afuera** (`tu_dia_fuentes.py`): siempre desde el
servidor, con 2 s de tiempo máximo y caché en la base (`CacheExterna`,
clave / valor JSONB / vence: Render corre un proceso por núcleo y un caché
en memoria se pediría una vez por proceso). Clima media hora, dólar hasta la
medianoche, centroides un mes; una falla se recuerda cinco minutos. Un
tercero caído vale `None` en esa pieza y la respuesta sale igual con 200.

**Dónde está la persona** (para el clima), en el orden del pedido: las
coordenadas de su domicilio; si no tiene, el centroide de su localidad según
Georef; si tampoco, su seccional. Se redondean a dos decimales (~1 km) para
la consulta y **nunca llegan al navegador** (lo verifica un test sobre la
respuesta). Fuera de la Argentina no se pide.

**La hora la dice el servidor** (`hora_ba`), como el "hoy" del Panel
Sindical; el navegador solo la hace avanzar.

**Lo que hay que revisar antes de mostrarlo a un sindicato real**: las
efemérides marcadas en duda (días del gremio de la construcción y del
gastronómico, la ley 11.544 de la jornada de ocho horas, etc.); que los
botones de consumidor (Res. 424/2020 y 316/2018) sigan vigentes; 04-10
(Houssay como Día de la Ciencia); y que 16 días del año, sin política, se
quedan solo con efemérides marcadas como políticas: esos días el rubro no
aparece y rota lo demás.

**El módulo que no aparecía (2026-10-24, Admin 0.70.02, Plataforma 0.56.02).**
Recién desplegado, SDN no encontró «Tu día» en Apariencia de La Bancaria: el
bloque solo se dibujaba con el módulo prendido, y La Bancaria lo había
perdido. La causa: guardar la ficha de un sindicato en `/plataforma`
reemplazaba la lista entera de módulos por las casillas tildadas, y una
pantalla abierta antes del despliegue no tenía la casilla de «Tu día». Tres
cambios: (1) el formulario manda una casilla oculta `modulos_ofrecidos` por
módulo que muestra y `main._modulos_tras_editar` solo cambia esos (un
formulario sin la lista, de una versión anterior, no apaga nada); (2) «Tu
día» pasó a `MODULOS_INICIALES` y la migración `a9d4e7c2f1b8` lo devolvió a
donde se había perdido; (3) Apariencia muestra el bloque SIEMPRE, con un
sello Prendido / Apagado y, apagado, un aviso de que los afiliados no lo ven
y lo prende Colm3na, con los controles quietos. Regla de SDN: un módulo que
no aparece no se puede adivinar.

## Auditoría de diseño y plan de mejoras (2026-10-24)

Ocho revisores (agentes) miraron las 61 pantallas en escritorio y teléfono,
en los dos modelos, contra Impeccable y las reglas de la casa: 228 hallazgos
en un informe interactivo (https://claude.ai/artifact/3AjvDVA5Xe3oZHMCMiNiP1)
donde SDN decidió cada uno (110 aceptados, 18 sin cambios, 16 con otro
cambio). El método quedó escrito para repetirlo en "Método de auditoría de
diseño con revisores" (https://claude.ai/artifact/V2phdzEfFUjZ6cQn2qHYXj).
Orden acordado: migrar primero (empresa, plataforma, las pantallas que
quedaron viejas y el Panel Sindical v2, que reemplaza a la v1) y arreglar
después.

**Bloque 1, componentes compartidos** (Trabajador 0.52.02, Admin 0.70.03,
Plataforma 0.56.03): en el panel, Inicio/Salir va al pie del riel lateral en
escritorio y deja de tapar la columna de acciones (`--flota-quieta`, que
`flota.js` respeta); en la portada del afiliado, Salir va quieto arriba en el
teléfono; las tablas del teléfono llevan una sombra en el borde que avisa que
la fila sigue; las explicaciones del panel a 72 caracteres; un solo estilo de
campo en Laguna (blanco con borde de 3:1); «Acerca de» legible y al pie; el
segundo nivel de pestañas (Empleadores > Trámites) como pestañas de texto con
subrayado. En los ingresos: el `body` dejaba sin scroll el registro largo
(`overflow:hidden`, ahora `overflow-x`, y `align-items: safe center`), las
pestañas y «Olvidé mi clave» a 44 px, la banda tipo pasaporte con
`aria-hidden`, «Tu CUIL» en el ingreso del panel y la recuperación con sus
tres pasos y la salida para quien no tiene mail en el sindicato. Tests:
`test_componentes_compartidos.py`, un test por hallazgo.

**Bloque 2a, la app de la empresa en los dos modelos** (Trabajador 0.53.01):
la portada y la app del empleador dejan la retícula de colmena y se ven en
Laguna y en Noticiero, con hojas propias (`static/temas/<modelo>-empresa*.css`)
calcadas de las del afiliado. La empresa elige su modelo como el afiliado
(`CuentaEmpleador.tema`, migración `b3e7f1c9a2d5`, `POST /api/empresa/apariencia`,
sección Apariencia del perfil); vacío = el modelo de afiliados de su sindicato
(`Sindicato.tema_afiliados`), y `db.apariencia_de` acepta el rol `empresa`.
La portada copia la estructura de la del afiliado y cada acceso dice su
estado real (mensajes sin leer, trámites en curso) con los últimos tres
mensajes debajo; cada pestaña tiene su `titulo-pagina`; Salir con rótulo;
estados vacíos con qué hacer. De paso: el ancho «mitad»/«tercio» de los
campos del formulario de trámite de empresa no funcionaba (el CSS apuntaba a
un id que no existe). Tests: `test_tema_empresa.py`.

**Bloque 3, las pantallas que habían quedado viejas** (Trabajador 0.53.01,
Admin 0.71.01): Notificaciones y Convenio del afiliado y Resultados de
encuesta del panel toman el modelo de la persona (hojas
`<modelo>-notificaciones.css`, `-convenio.css`, `-encuesta-resultados.css`,
que copian solo lo común de las de app y panel: si estas cambian, aquellas no
se enteran solas). Notificaciones: sin la franja oscura, el título con su
contador y «Marcar todas leídas», objetivos de 40 a 44 px, la bandeja
ordenada por fecha (`notificaciones_de_trabajador` por `enviado_en` desc,
antes salía desordenada), «Hoy»/«Ayer» con la fecha del servidor, 20 avisos y
«Ver anteriores», lo de más de un mes agrupado por mes y solo el punto del
aviso más nuevo late, tres veces. Convenio: «Tu convenio» y un estado vacío
que ofrece hacer la consulta como trámite. Resultados: título de la casa con
la bajada del modo y el período, el calendario plegado en un botón, números
en formato argentino también en los ejes, cuatro colores del modelo en la
evolución (punteado de la quinta en adelante), Inicio/Salir como en el
panel, y en el mapa el zoom abajo, más margen y las burbujas que se pisan
corridas unos píxeles. El color de lo elegido en Resultados pasa a ser el del
modelo y no el `color_destacado` del sindicato. Tests:
`test_tema_pantallas_viejas.py`.

**Bloque 4, el Panel Sindical v2 reemplaza a la v1** (Admin 0.72.01; cierra
la decisión D9 de `PLAN_DASHBOARD_V2.md`, que SDN tomó al pedir el plan):
`/admin/dashboard` sirve la v2 en todos los entornos, también la demo, con
las mismas puertas que tenía la v1; `/admin/dashboard-v2` redirige ahí con la
misma query; `templates/dashboard.html` y `static/dashboard.js` se borraron
(los endpoints `/admin/dashboard/*` no cambiaron). Los dos modelos con
`static/temas/<modelo>-tablero.css`, y los gráficos leen sus colores de
`--graf-*` (los de estado nunca toman la marca). De la auditoría: un gráfico
vacío dice qué pasa y ofrece ampliar el período o quitar filtros, ejes de
conteo sin decimales, el panel abre en los últimos 30 días (antes «Hoy»), la
fecha del encabezado sin mayúsculas en cada palabra y corta en el teléfono,
el explorador como fichas en el teléfono, la leyenda de Trámites con los
colores fijos de cada estado, el aviso de movimiento reducido en una línea y
descartable, «ayer: N» en vez de una caída en rojo con «Hoy», el semáforo que
avisa que la lista se desliza y el zoom del mapa abajo. El núcleo de estado
(`test_dashboard_v2_nucleo.py`) ya no se compara contra la v1 viva: antes de
borrarla se fijaron 38 direcciones y tres secuencias con lo que la v1
producía. El robot de paridad e2e queda en skip. Tests: `test_tema_tablero.py`.

**Bloque 2b, plataforma en los dos modelos** (Plataforma 0.57.01): la
portada, el panel (con todas sus pestañas y las cuatro de Uso de IA) y
Usuarios de plataforma dejan la mesa y la colmena y se ven en Laguna o
Noticiero, **siempre con la paleta de Colm3na** (plataforma no tiene
sindicato). Cada usuario elige su modelo (`UsuarioPlataforma.tema`, migración
`b3e7f1a9c5d2`, `POST /plataforma/apariencia/mia`, «Tu modelo» en la portada;
`db.apariencia_plataforma`); el genérico no tiene fila y no puede guardarlo.
Hojas `static/temas/<modelo>-plataforma{,-portada}.css`; la tira sale de
`_plataforma_nav.html` y va como riel en escritorio; Inicio/Salir con rótulo;
botón «Elegir archivo» con el nombre del archivo en todas las cargas; las
ayudas de Marca reescritas según lo que pintan hoy; en Modelos, una barra al
pie solo mientras hay cambios sin guardar; en Enmascarado, el botón de
borrar imágenes solo si hay; el tope sindical acepta coma o punto; y las
explicaciones de Uso de IA sin nombres de archivos internos. Queda a medias
G8-30: el campo de los topes sigue sin aceptar puntos de miles (lo exige
`test_topes_base_imponible`), con la regla escrita al lado. Tests:
`test_tema_plataforma.py`.

**Bloque 5a, la app del afiliado** (Trabajador 0.54.01), los 14 hallazgos
aceptados: un beneficio sin foto es una lámina tipográfica (no una caja
vacía) y una novedad sin foto no lleva miniatura de relleno; el carrusel con
más de seis beneficios dice «N de M» y en el teléfono tiene flechas de 44 px
al pie; el pronóstico de «Tu día» escribe el día de cada máxima; en
Novedades, un solo nodo por entrada y «Leer ›»; Mis aportes con un solo
título y ARCA sin «↗» (con «se abre en otra pestaña» para lectores). En
Trámites: primero lo que pide atención y después por último movimiento
(`tramites_de_trabajador` por `actualizado` desc), un color por estado
(terminado en gris, respondido en verde, en tratamiento en ámbar, iniciado
con contorno), el último mensaje en dos renglones y la barra de cuatro tramos
con sus nombres. Y el número de expediente sin tildes: `db.prefijo_expediente`
quita los acentos de la sigla (salía «UNIÓF…») y el buscador encuentra el
número con o sin tilde. Los ya cargados no se reescriben. Queda el mismo
problema en el código de credencial (`db.generar_codigo_credencial`). Tests:
`test_auditoria_afiliado.py`.

**Bloque 5c, el panel desde Noticias hasta Apariencia** (Admin 0.73.01), 36
de los 37 hallazgos aceptados (G5-11 era un error de los datos de prueba).
Lo que más cambia: la bandeja de Trámites abre en «Sin terminar» con lo que
más espera arriba y pastillas por a quién le toca, con el nombre de la
persona (`tramites_del_sindicato` lo trae de `CuentaTrabajador` en una sola
consulta) y un color por estado (ámbar lleno lo que le toca al sindicato,
contorno lo que espera al afiliado, verde lo terminado); el constructor de
Encuestas pasa a la hoja de trabajo del de Trámites (riel, «?», guardar al
pie, vista del afiliado fija) sin cambiar lo que guarda, y el modo arranca
sin elegir: `POST /admin/encuesta` rechaza una encuesta nueva sin modo, que
antes nacía nominal sin avisar. Además: en la lista de encuestas, Resultados
como acción principal y Cerrar/Borrar aparte con confirmación, cerradas en
gris, «3.ª toma de …» y participación con porcentaje y barra; destino y
leídos de Notificaciones en lenguaje de persona; beneficios con miniatura;
Empleadores sin la columna Estado y con estados vacíos que invitan a actuar;
Listas en filas con la clave dentro de la pastilla; en Usuarios la matriz de
permisos plegada con un resumen de lo que cambia; y en Apariencia un botón de
guardar al pie de cada formulario con aviso de cambios sin guardar, la prueba
de lectura con muestras de color en vez de números y los interruptores en el
color del modelo. Tests: `test_auditoria_panel_b.py`.

**Bloque 5b, el panel desde la portada hasta Aprendizaje** (Admin 0.73.01),
los 29 hallazgos aceptados. Lo que más cambia: **el padrón se pagina en el
servidor** (`db.pagina_del_padron`, `GET /admin/trabajadores/lista`, que
devuelve las filas ya dibujadas con `_padron_filas.html`; busca por CUIL o
nombre sin importar tildes y el recorte por seccional sigue en la consulta,
`db._consulta_padron`), las acciones de cada fila se agrupan en un menú
«Más» y la ubicación repetida dejó de mostrarse; **la carga masiva tiene
ensayo** (`/admin/trabajador/masivo` con `ensayo=1` recorre la lista con el
mismo código sin escribir y devuelve cada línea que quedaría afuera con su
motivo); y **la portada del panel dice el estado de cada acceso**
(`db.estado_portada_panel`, contado en SQL con el mismo recorte por
seccional, cláusula, área y permiso que las pestañas). Los números salen en
formato argentino en un solo lugar (`formato_ar.py`, filtros de Jinja
`miles`/`pesos`/`porcentaje`/`periodo_corto`/`cuil`, y su espejo
`static/numeros_ar.js`, comparado por un test). Además: fechas de Reportes
con «desde» y «hasta», el contador junto al título, «Enviado» solo cuando
puede haber no enviados, paginación arriba y abajo; Reglas con título de
alta y vigencias en castellano; Conceptos con leyenda visible; los formularios
de alta con rótulos y grupos (estructura en `static/panel_formularios.css`);
Aprendizaje con zona de carga visible y el porqué del botón deshabilitado.
G4-04 junta el círculo de perfil con el saludo (72 px), lo que deshace el
agrandado del 2026-10-23. Tests: `test_auditoria_panel_a.py`.

**Segunda vuelta de la auditoría y tanda 2** (Trabajador 0.54.02, Admin
0.73.02, Plataforma 0.57.02). Con todo migrado se volvieron a capturar las
pantallas y cuatro revisores miraron lo migrado contra lo pedido en la
primera vuelta: de 70 hallazgos anteriores, 63 resueltos y 7 a medias; 42
nuevos, ninguno grave (informe https://claude.ai/artifact/TUWmGHT2R8FwNqhohuzvAu,
SDN aceptó 36, pidió 1 cambio y dejó 5). La tanda 2 los aplicó con tres
agentes. **Empresa**: el sin leer en el color del modelo (el rojo solo en el
globo), la línea «N sin leer de M», los estados de trámite con las mismas
clases y colores que el afiliado (un test compara las dos hojas), Inicio/Salir
de 44 px en el teléfono y en el mismo lugar que en la portada, y la barra de
identidad y la tira alineadas con la columna (`--emp-col`). **Plataforma**:
Inicio/Salir al pie del riel como en el panel, Sindicatos y Topes en fichas
en el teléfono y las demás tablas con aviso de que se deslizan, encabezado
fijo en Topes, campos de Laguna con borde de 3:1 y de 16 px en el teléfono,
«Borrar» como botón, colores en grilla y el estado de un usuario que dice qué
le falta. **Los avisos de error de los cuatro ingresos van en rojo fijo**
(`--alerta: #c0392b`), ya no en el acento configurable. **Tableros**: «Volver
al panel» en el Panel Sindical (`enc_volver`), números argentinos en los ejes
y CUIL con guiones (`panel_v2/formato.js` sobre `numeros_ar.js`), el
explorador del teléfono en fichas de dos renglones, un solo encuadre y
separación de burbujas para los dos mapas (`MapaMT.encuadrarTablero` y
`separarBurbujas`), y en Resultados el historial apilado en el teléfono, el
Ritmo como respuestas de la última semana contado con la fecha del servidor
y la leyenda de Evolución con la muestra real de cada línea.

**Se retiró «Portada clara»** (R2-03; nota de SDN: «verificar que nada quede
dependiendo de esta opción»). Con los dos modelos la portada la pinta el
modelo y la casilla ya no hacía nada. Salió de Nuevo sindicato, de su edición
y de Marca; las rutas ya no la reciben, `marca_sindicato()` y
`marca_plataforma()` no la exponen, las portadas del afiliado, del panel y de
plataforma van siempre `oscuro`, y se borraron las 69 reglas `body.claro` que
quedaban muertas en `marca.css`, las hojas de portada del panel y tres
plantillas. Las columnas (`Sindicato.portada_clara`, `admin_portada_clara`,
`ConfiguracionPlataforma.portada_clara`) **siguen en la base, sin migración**:
no las lee nadie (`test_portada_clara.py` lo verifica) y solo
`medir_dashboard.py` las escribe al sembrar. Tests: `test_tema_empresa.py`,
`test_tema_plataforma.py`, `test_portada_clara.py`, `test_tema_tablero.py`,
`test_tema_pantallas_viejas.py`.

**XSD, el método convertido en kit** (2026-10-25, pedido de SDN: «que solo
haya que decirle a Code "revisá mi proyecto con XSD"»). Lo que se usó en las
dos vueltas vivía en el scratchpad de la sesión y se perdía con el contenedor.
Ahora está en `xsd/`, como `xsk/`:
- el método y sus lecciones (`METODO.md`);
- los tres encargos como plantillas (revisor, segunda vuelta, equipo que
  aplica);
- `herramientas/xsd.py`, con capturar, hoja de contacto, brief, informe,
  decisiones, previos, encargos y avance, y `capturar.cjs`, que lee todo de
  una **ficha** por proyecto;
- la página del informe sin nada de Colm3na adentro: título, variantes, aviso
  y clave de guardado salen de `datos.json`;
- el mod de la ventana de avance, que ahora lee `xsd-trabajo/avance.json` de
  la raíz del proyecto;
- la skill `/xsd`.

Lo único propio de cada proyecto es la ficha y el script de sesiones. El de
Colm3na (`xsd/proyectos/mitrabajo/sesiones.py`) resuelve lo que en las vueltas
se hizo a mano:
- elige el sindicato con más padrón, o el de `XSD_SINDICATO`;
- da a cada `quien` su propio afiliado;
- crea el operador de cada `quien` si no existe;
- solo deja elegido el modelo de la empresa y de plataforma para quien
  corresponde.

Quedan versionados el inventario de 60 pantallas, el contexto para los
revisores y los consolidados de las dos vueltas, que son el punto de partida
de la próxima. Probado de punta a punta en local: capturas, hoja, brief,
informe y decisiones. Tests: `test_xsd.py`.

**XSD en su propio repositorio** (2026-10-25, mismo día, pedido de SDN). El
kit se mudó a `snavello/xsanders-design-kit`, armado como mercado de plugins
de Claude Code con dos: `xsd`, la skill, y `avance-agentes`, el mod de la
ventana, que es opcional. Tiene sus propios tests y CI.

La decisión de diseño fue poner TODO lo genérico adentro de la carpeta de la
skill (`METODO.md`, `plantillas/`, `herramientas/`, `informe/`) y nombrarlo
como `<kit>`, la «Base directory» que Claude Code da al cargar una skill. Así
la misma skill funciona instalada como plugin o copiada a `.claude/skills/xsd/`.
Lo de cada proyecto queda en el proyecto, en `xsd/proyectos/<p>/`.

En este repositorio no se instaló el plugin: se copió la skill, fijada a un
commit (`ORIGEN.md`), con el mismo criterio que Impeccable. La razón es que
`/xsd` tiene que andar en cualquier sesión, también en la nube, sin depender
de instalar nada ni de llegar a otro repositorio. El repo del kit nació
privado y SDN lo hizo **público** el mismo día, para que cualquiera lo
instale con los dos comandos de `/plugin` sin pedir acceso. `test_xsd.py` compara
el SHA-256 de cada archivo de la copia contra los de `ORIGEN.md`, para que
nadie la edite acá y se separe del kit.

**El catálogo de estilos de XSD** (2026-10-25/26, pedido de SDN). Es un
complemento del kit: un catálogo estándar de estilos para mirar opciones de diseño
antes de pedir un mockup o un plan. La segunda etapa (las otras tres pantallas,
mockup del sistema de la persona, sugerencias y plan) queda para después.

Cómo se hizo:
- **Extracción.** Cinco agentes leyeron los lienzos del concurso (rondas 2 a 8,
  la final y las seis familias del concurso principal) y otras propuestas
  (Constructor, UBoard, Pádel, Oliva, notificaciones), y dejaron 113 fichas con
  valores reales sacados del código: colores, tipografías, forma, recursos y las
  reglas CSS que dan la firma. Las fichas quedan en
  `xsd/proyectos/mitrabajo/catalogo/fuentes/`.
- **Portada común.** Una sola portada de teléfono de ACME, una red de servicios
  inventada, con ganchos libres para la firma de cada estilo. Cada estilo es una
  hoja CSS bajo `.e-<id>`, más un héroe propio si lo necesita.
- **Tres tandas, todas aprobadas por SDN:**
  1. 20 estilos curados.
  2. 20 más: muy claros, de color, grises con uno o dos colores, flúor y
     fotográficos. El dibujo en gris se cambió por siete fotos reales CC0 de
     StockSnap, buscadas en Openverse.
  3. 20 con movimiento. Las entradas arrancan con la clase `en-vista` cuando la
     portada aparece en pantalla, hay un botón para repetirlas y todos los
     estilos respetan la opción de reducir movimiento.
- **Pulido técnico:**
  - Las fuentes se juntan en un solo enlace de Google Fonts. Un corte ingenuo
    por `;` rompía el enlace entero.
  - El capturador espera a que las fotos estén decodificadas antes de capturar.
  - El preview publicado guarda en su base qué estilos van.


## Portada con dos notas de tapa y noticias «On top» (2026-10-26, Trabajador 0.55.01, Admin 0.74.01)

Pedido de SDN para balancear la portada del afiliado en los dos modelos.

- **Dos notas de tapa a la izquierda, Beneficios a la derecha.** En
  escritorio (≥1040 px) la grilla pasa de `"nov tus" "ben tus"` a
  `"nov tus" "nov ben"`: Novedades ocupa la columna ancha entera con las dos
  primeras noticias grandes (foto, fecha, título, bajada), separadas por un
  filete; Tus cosas y Beneficios van uno debajo del otro en el riel. La
  tercera noticia, que iba en un renglón chico, ya no se dibuja (sigue en
  «Ver todas»); la portada sigue pidiendo tres porque la cinta de Noticiero
  las usa. En el teléfono el orden no cambia.
- **Un 20% más chicas**, igual en los dos modelos: la foto de 340 a 272 px de
  alto (ahora alto fijo y ancho entero: con `aspect-ratio` 2:1 y tope de alto,
  en la columna ancha la foto no llegaba al borde derecho), el título de 34 a
  28 px en Laguna y de 52 a 42 px en Noticiero.
- **«On top»** (`Noticia.on_top`, migración `c4f8a2d6e1b9`): casilla en el
  paso «Cuándo y a quién» del alta. Mientras la noticia está vigente va
  primera; entre varias marcadas, la más nueva primero; las demás siguen en
  orden cronológico. El orden lo pone `db.noticias_vigentes` (un `sorted`
  estable sobre la lista cronológica), así que vale igual para la portada y
  para la pestaña Novedades. El panel muestra la marca en la lista y la
  sigue ordenando por fecha de carga. En la portada, la marcada lleva el chip
  «Destacada» y «Lo último» pasa a la más nueva de las demás.
- Tests: `test_noticias.py` (orden y alta/edición), `test_tema_laguna_portada.py`,
  `test_auditoria_afiliado.py`, `test_proporciones_temas.py`.

## El Asistente de trámites, segunda vuelta: varios trámites, veredicto e importador (2026-10-28, Plataforma 0.59.01)

Pedido de SDN del 2026-10-27, acordado en `PLAN_ASISTENTE_TRAMITES_V2.md`
(V1–V10). Rama `claude/festive-mayer-u4o69w`.

**Lo que pidió.** Tratar varios trámites a la vez («nuevo trámite» y ver los
generados), fondo claro, sacar las preguntas obvias (opciones si hay duda,
confirmación cuando haga falta, texto si no), lenguaje llano, y que el
resultado concluya seis cosas: si ya se puede importar, si conviene hacerlo a
mano guiado, si hace falta un prerrequisito (listas con datos), si hace falta
desarrollo y de qué complejidad, si se completa un formulario que ya existe,
y si hay que construir uno antes. Y llegar a incorporar el formulario al
sistema con los datos de cada sindicato, probando con La Bancaria.

**Motor (`asistente_tramites.py`).** Inferida nueva `previo` (+
`previo_nombre`): el formulario de Colm3na que se presenta antes; un
documento de afuera sigue siendo un campo archivo. Las `dudas` pasan de
texto a `{pregunta, sobre, opciones}`: `sanear_duda` toma las opciones de la
pregunta del catálogo si `sobre` la nombra (y elegir una la responde), o las
que la IA propuso (hasta seis, sin repetir); un texto suelto es una duda sin
opciones. `aclaraciones` (`{pregunta, respuesta}`) es lo que el analista
contestó con texto; va al prompt ("## Aclaraciones del analista") y al JSON
(`pendientes.aclaraciones`). `plan_importacion(cfg, sindicato)` resuelve POR
NOMBRE el destino por defecto (el área homónima de la seccional con
`ve_todas`, `seccional_central`), el mapa por seccional y el pase, con los
ids que el sindicato traiga, y lista lo que falta. `veredicto(...)` contesta
los seis puntos con sí / no / sin verificar y el porqué, más el titular y el
resumen; la complejidad sale de las brechas (`complejidad_de`: baja = solo
ajustes chicos, media = algo mediano, alta = un desarrollo grande); «a
mano, guiado» cuando hay un control que no existe, una regla que no compila,
una función a desarrollar u opciones dependientes; los prerrequisitos son
áreas, módulos y la lista que el formulario consulta (`necesita_lista`,
`lista_cargada`); el formulario previo se busca entre los del sindicato
(`formulario_existente`, por nombre normalizado, entero o contenido). Brecha
nueva `previo` (ajuste, mediano): hoy no se puede exigir como requisito
haber presentado otro formulario, el área lo verifica. El caso dorado del
kit escolar se regeneró (`respuestas.previo`, `pendientes.aclaraciones`).

**IA (`asistente_tramites_ia.py`).** El esquema de `dudas` pide objetos con
`sobre` (enum de las trece claves o vacío) y `opciones`; el prompt pide
pocas dudas (dos o tres), solo lo que cambia el formulario o el circuito,
con opciones cuando admiten respuestas típicas, y explica qué es `previo`.

**Rutas (`main.py`).** `_sindicato_para_asistente` suma
`seccionales_detalle` (id, nombre, `ve_todas`), ids en las áreas, las
`listas` cargadas (plantilla, nombre, seccional, filas) y los `formularios`
existentes (`db.formularios_para_asistente`, liviano). `POST /casos/{id}`
actualiza un caso (`db.actualizar_caso_herramienta`): guardar un trámite ya
guardado no crea otro. `POST /importar` (`_importar_tramite`): con el
sindicato del caso, crea primero los encadenados y después el principal,
todo con `borrador=True` (inactivo, el afiliado no lo ve), campos por
`_campos_tramite_validos(..., borrador=True)`, requisitos por
`requisitos_saneados`, destino y mapa por los ids del plan, pase por nombre,
código renumerado si ya está tomado (`_codigo_libre`: KE27 → KE27B); con
`ensayo: true` devuelve lo mismo sin escribir; si una creación falla, borra
las de esa misma importación. Lo que no se resolvió (área que falta, módulo
apagado, lista sin cargar, formulario previo a construir, controles `x_`)
se devuelve como `pendientes` y el borrador se crea igual: lo termina quien
lo publica. Con `caso_id`, la importación queda registrada en
`diferencias.importaciones` (quién, cuándo, ids) y el caso pasa a
`aplicado`. Decisión dicha: el sindicato sale del caso y no de la sesión,
porque es una herramienta de plataforma; el contrato de 2026-10-16 pedía el
permiso `tramites_formularios` del panel, que acá no aplica.

**Pantalla (`static/asistente_tramites/app.js` + `asistente.css`).**
Reescrita como la hoja de trabajo A del constructor, en claro: riel con
«+ Nuevo trámite», los cuatro pasos con su estado y la lista «Trámites
tratados» (nombre, sindicato, chip del veredicto, «importado»); el área
cuadriculada con la hoja blanca; la vista del afiliado fija a la derecha
con «Hasta ahora» (el titular del veredicto) mientras no se está en el paso
4. «Lo que entendí» muestra las trece respuestas como frases con selector en
cinco grupos (quién lo pide, quién lo atiende, cómo termina, cuántas veces y
cuándo, antes de este trámite), con el globo «?» de ayuda y las marcas IA /
supuesto; arriba, «Lo que no quedó claro» con cada duda y sus opciones como
chips o un campo de texto con «Responder», y «Lo que aclaraste». El paso de
las seis preguntas una por pantalla se fue. «Los datos» conserva las
tarjetas por dato (con subir / bajar). «El veredicto»: titular, resumen, la
complejidad, los seis puntos con ✓ / — / ?, «Importar a <sindicato>…»
(ensayo con la tabla de lo que se crearía y lo pendiente, y «Confirmar la
importación»), «Guardar trámite / Guardar cambios», el estado del caso, la
nota, «Ya importado», y plegadas las secciones de siempre (circuito con
diagrama o lo que ve el afiliado, antes de publicarlo, para hacerlo a mano,
prompt para Code, JSON). Brechas se abre desde el riel. Mismos tokens de
movimiento; `localStorage` pasa a `asistente-tramites-v2`.

**Tests.** `test_asistente_importar.py` (sindicato con la estructura de La
Bancaria: Sede Central `ve_todas`, Rosario y Córdoba, Acción Social en dos
de las tres, un formulario previo existente): el sindicato completo, el
veredicto con lo que falta, el formulario previo existente o a construir,
un trámite simple importable ya, la complejidad, el ensayo que no escribe,
la importación real (borradores, destino, mapa, pase, requisitos, registro
en el caso, estado `aplicado`, renumeración del código, el panel lo lista
como borrador) y actualizar un caso sin duplicarlo. Los tres de siempre
actualizados (13 preguntas, dudas como objetos, la pantalla nueva) y el
robot `e2e/test_robot_asistente_tramites.py` reescrito al flujo nuevo
(pasó contra el servidor local con el Chromium preinstalado,
`E2E_CHROMIUM_PATH`). Humo con Playwright sobre La Bancaria (humo): del
relato a la importación confirmada y el borrador en `/admin`.

**Ajustes tras la prueba de SDN (misma noche, Admin 0.74.02, Plataforma
0.59.02).** Tres cosas que salieron de probar un trámite sencillo (un
subsidio por matrimonio):
- **El formulario viene con el nombre y el documento de quien lo pide.**
  `validaciones_tramite.DATOS_SISTEMA` suma `nombre` y `cuil` (con su ayuda
  y su cálculo en `db.contexto_validaciones`), y el motor
  (`campos_colm3na(..., con_solicitante=True)`, `CAMPOS_SOLICITANTE`) pone
  adelante del formulario principal dos campos extraídos del padrón
  («Apellido y nombre», «CUIL»; calculado con ingreso, ancho mitad), que el
  afiliado ve completos y puede corregir con aviso al operador, como todo
  extraído. Un campo de la IA que los repita se descarta
  (`_ETIQUETAS_SOLICITANTE`), y el prompt le dice que no los pida. No cuentan
  como preguntas en el veredicto ni en el importador. La vista previa los
  dibuja completos (Pérez, Juan · 20111111112).
- **Terminar con un pago no es pagar desde Colm3na.** La IA había decidido
  que el subsidio se pagaba desde Colm3na y eso dejó un desarrollo de
  complejidad alta que no hacía falta. Inferida nueva `pago_colm3na`
  (cuando `fin = pago`; recomendada «no: el sindicato paga por su circuito y
  avisa por el chat»): la brecha `pago` se dispara solo con «sí». Y el
  prompt pide una duda con opciones (`sobre: fin` / `atiende`) cuando el
  relato no dice cómo termina o quién atiende, en vez de suponerlo en
  silencio.
- **Guardar explica y pide confirmación.** SDN tocó «Guardar trámite» y
  guardó de una. Ahora abre un recuadro que dice qué hace (queda en la lista
  de la izquierda; no toca el sindicato) con «Sí, guardar» / «Cancelar»;
  «Importar» ya ensayaba y pedía confirmación. Debajo de los dos botones se
  lee qué hace cada uno.
Tests: `test_el_pago_fuera_de_colm3na_no_es_brecha_y_el_solicitante_no_se_pide_dos_veces`
(motor) y `test_el_formulario_importado_abre_con_el_nombre_y_el_cuil_del_afiliado`
(importa, publica y abre desde la app del afiliado: los dos campos vienen
completos). El caso dorado se regeneró (dos campos más, `pago_colm3na`).

## El listado de trámites con sus respuestas (2026-10-28, Admin 0.75.01, Plataforma 0.59.03)

SDN, probando el asistente: «cuando falta desarrollar un listado de
trámites no se informa como pendiente, es solo agregar una vez un filtro
más complejo en las consultas de trámites del sindicato que podemos hacer
ahora». Se hizo en el mismo bloque y la brecha `exportar` salió del
asistente (era la 4 de las «seis brechas» del BACKLOG).

- **La consulta** (`db.listado_tramites`): los pedidos de UN formulario con
  todas sus respuestas, por `_recortar_tramites` (área y seccional del
  operador, en la consulta), con los filtros opcionales de estado y de
  seccional del afiliado (por el padrón: `Tramite` guarda el CUIL). Las
  respuestas de archivo salen como el nombre del archivo, nunca los bytes;
  los separadores no son columnas; un campo retirado se marca.
- **La ruta** (`GET /admin/tramites/listado.csv`, sección
  `tramites_recibidos`, clase de alcance «seccional»): CSV con `;` y BOM,
  columnas Expediente, Iniciado, Actualizado, Estado, Apellido y nombre,
  CUIL, Seccional, Área a cargo y una por pregunta. Un estado desconocido o
  una seccional ilegible, 400; una seccional fuera del alcance, 403; un
  formulario de otro sindicato, 404. **Cada descarga queda registrada** en
  la tabla nueva `DescargaListado` (migración `d9e1b3c5a7f2`: sindicato,
  formulario, usuario, filtros, filas, fecha), por lo mismo que
  `EventoEncuesta`: una planilla con nombres y documentos de familiares es
  dato sensible y tiene que poder saberse de dónde salió.
- **La bandeja** (`templates/admin.html`, `#tr-listado`): debajo de los
  filtros, «Listado con las respuestas» con el formulario, el estado y la
  seccional (solo si hay más de una a la vista) y «Descargar CSV», con su
  globo «?».
- **El asistente**: `exportar` fuera de `BRECHAS`; «¿Necesitan un listado
  de los pedidos?» sigue siendo una inferida (arma el circuito) pero ya no
  dispara brecha; los datos que circulan nombran el CSV de Trámites y la
  instrucción suma el paso «listado». El caso dorado se regeneró.
- Tests: `test_listado_tramites.py` (columnas y filas, filtros, el admin
  local solo su seccional y 403 si elige otra, 404 ajeno, registro de cada
  descarga, la bandeja lo ofrece). `test_alcance_seccional_panel.py`
  clasifica la ruta; `test_migraciones.py` compara la tabla nueva.

**Rehecho al día siguiente (2026-10-29, Admin 0.75.02).** SDN, al verlo:
«hay algo que no se entendió y que resolviste mal. Cuando hablé de poner un
filtro a los trámites no es solo para generar un CSV, no tiene sentido.
Ponés los filtros para todo el listado y con lo filtrado bajás a CSV.
Simple». El formulario aparte (`#tr-listado`) con sus tres selectores se
borró. Lo que quedó:

- **Los filtros son de la bandeja**: a la fila que ya tenía nombre o CUIL,
  expediente y estado se le sumaron **formulario** (`#f-tramites-tipo`) y
  **seccional** (`#f-tramites-seccional`, solo con más de una a la vista),
  y las filas llevan `data-tipo` y `data-seccional` (la seccional del
  afiliado sale del padrón por CUIL, `tramites_del_sindicato` la trae en
  la misma consulta). `filtrosTramites()` lee los filtros UNA vez y los
  usan la tabla (`filtrarTramites`) y el CSV (`descargarListadoTramites`):
  no hay dos lecturas que se desincronicen. El grupo de la pastilla cuenta
  solo cuando no hay búsqueda ni estado elegido, como ya era.
- **«Descargar CSV» baja lo que se ve**: arma la query con los mismos
  valores (`tipo_id`, `estado` o `grupo`, `seccional_id`, `q`,
  `expediente`) y el servidor los vuelve a aplicar dentro del alcance.
  `db.listado_tramites` ya no exige formulario: con uno, una columna por
  pregunta; sin él, las columnas comunes más «Formulario». `q` sigue la
  regla de la pantalla (solo dígitos = CUIL, si no, nombre);
  `db.GRUPOS_TRAMITE` define las pastillas una vez (la plantilla tiene su
  espejo en JS). Con cero filas visibles el botón queda deshabilitado.
- **El registro** admite formulario en NULL (migración `e2a4c6b8d0f1`,
  `tipo_tramite_id` nullable) y el texto de `filtros` dice todo lo que se
  pidió («formulario KIT · estado terminado», «busca «ana»»).
- Tests: `test_listado_tramites.py` suma la descarga sin formulario con sus
  filtros y la bandeja con los dos selectores nuevos y sin el formulario
  aparte. Humo con Playwright sobre la bandeja: filtrar por formulario,
  bajar, ver el botón apagado sin filas, limpiar y bajar todo.

## El Laboratorio de modelos (2026-10-29, Plataforma 0.60.01)

**Pedido de SDN.** Diversificar el uso de la API que lee recibos, pero solo
en un módulo de prueba aislado: comparar rendimiento y costo de otros
modelos (las primeras pruebas, Kimi K3 y Qwen 3.8) sin tocar la app real.
El banco de pruebas de `/plataforma` ya comparaba modelos, pero solo los de
Anthropic y con la clave de la plataforma.

**Qué se hizo.** Una herramienta más en `/entornos` → Herramientas
(`/entornos/herramientas/laboratorio-modelos`), con la misma puerta que las
otras dos (pase o sesión de plataforma; 404 en demo), que replica el banco
de pruebas y lo adapta:

- **Motor `laboratorio_modelos.py`**, sin `db`: catálogo de proveedores
  (`data/laboratorio_modelos.json`; Anthropic sale de `precios_ia`, para que
  no pueda haber dos precios), la llamada en formato OpenAI (`/chat/
  completions`, imagen como data URL, `json_object`, `extra` por proveedor),
  el armado del resultado (mismo `resumen_comparable` y `comparar_lineas`
  del extractor), el borrado de identidad antes de guardar y el resumen por
  modelo sobre todos los ensayos. `_post` es la única salida a la red y los
  tests la reemplazan.
- **Mismo prompt para todos**, a propósito: si un modelo necesita otro
  prompt, eso es parte de lo que se mide.
- **Cada proveedor con su clave por variable** (`MOONSHOT_API_KEY`,
  `DASHSCOPE_API_KEY`, más `*_BASE_URL` opcional). Sin la variable el modelo
  se ve pero no se puede tildar; el servidor lo rechaza con 422 nombrando la
  variable antes de gastar.
- **Ensayos** en `CasoHerramienta` (`herramienta="laboratorio"`, sin
  migración): por modelo, tokens, tiempo, costo, campos iguales a la
  referencia y la lectura SIN nombre, CUIL ni legajo. Estados, CSV con una
  fila por modelo y ensayo, y **resumen por modelo** (ensayos, leídos,
  tiempo mediano, costo promedio, coincidencia). Los descartados no cuentan.
- **Las lecturas de Anthropic van a UsoIA como `prueba`** (gasto real de la
  misma clave, como el banco); las de otros proveedores no: UsoIA es el
  consumo de Anthropic y su catálogo de precios.
- **Tapar antes de mandar**, tildado por defecto cuando `ENMASCARADO` está
  prendido: todos los modelos reciben la imagen cubierta y la identidad se
  rearma acá. Con el enmascarado apagado, aviso ámbar; con
  `MOCK_EXTRACTOR=1`, aviso rojo (los Claude no llaman a la API; los otros
  sí).
- La pantalla es standalone, "colmena nocturna" como la Calculadora, en
  vanilla JS, con tres pestañas (Ensayar, Ensayos guardados, Resumen por
  modelo). Probada en navegador real sin errores de consola.

**Investigación (2026-10-29).** Kimi K3 existe (julio 2026) y ya tiene
sucesor, Kimi K3.1 Pro (23-oct), más barato (2/10 contra 3/15). Qwen 3.8 es
la familia vigente de Alibaba: `qwen3.8-flash` (0,15/0,47), `qwen3.8-max`
(2/6), `qwen3.8-27b` (0,5/3), todos con imagen. Alibaba regala 1 M de
tokens por modelo por 90 días en Singapur; Moonshot no regala nada a
cuentas internacionales (recarga mínima de US$ 1 y 3 pedidos por minuto en
el nivel 0). Los precios de Moonshot salen de su endpoint en OpenRouter
porque la tabla oficial se dibuja con JS. Todo, con lo que no se pudo
verificar, en `docs/LABORATORIO_MODELOS.md`.

**Lo que queda.** Cargar las claves en Pruebas (SDN), apagar el mock si
sigue prendido, y correr el primer lote de ensayos con los recibos
sintéticos de La Bancaria. Un proveedor nuevo (OpenRouter si la tarjeta no
entra en Moonshot) es una entrada en el JSON.

## OpenAI en el Laboratorio de modelos (2026-10-29, Plataforma 0.63.01)

SDN consiguió una clave propia de OpenAI y pidió sumar sus modelos «con el
mismo método»: una entrada en el catálogo, la clave pegada en la pantalla,
sin tocar la app. El proveedor entró como `openai` en
`data/laboratorio_modelos.json` con los **cuatro GPT vigentes** al
2026-10-29 según developers.openai.com/api/docs/models: `gpt-6.1-sol` (2/10),
`gpt-6.1-terra` (1/5), `gpt-6-luna` (0,10/0,50) y `gpt-6-astra` (10/50),
todos con imagen y todos razonan.

**Dos dialectos nuevos en el catálogo, no en el código.** Chat Completions
sigue soportado en OpenAI, pero sus modelos que razonan rechazan `max_tokens`
(exigen `max_completion_tokens`, y los tokens de razonamiento cuentan contra
ese tope: los 8.000 no se bajan) y rechazan cualquier `temperature` fuera del
valor por defecto. En vez de ramas por proveedor en `_leer_openai`, el
catálogo gana `tope_salida` (cómo llama el proveedor al tope de salida; por
defecto `max_tokens`) y `quitar` (parámetros que se sacan del pedido, en el
proveedor o en el modelo). Kimi, que solo acepta `temperature: 1`, sigue
resolviéndolo con `extra`; OpenAI lo saca con `quitar`. `reasoning_effort:
none` devuelve 400 en Chat Completions y Astra y Sol no lo aceptan de ningún
modo, así que los cuatro van con `low`, el mismo criterio que los Claude que
razonan.

**Lo que se verificó y lo que no.** Precios y modelos leídos de la
documentación oficial (pricing, models, guía de razonamiento, guía de
imágenes: parches de 32×32 px, ×1,2 en Astra). No se corrió contra la API
real desde el repo: la primera lectura con la clave de SDN en Pruebas es la
prueba. Sin crédito gratis para cuentas nuevas (recarga mínima US$ 5). Test
nuevo: el pedido a OpenAI lleva `max_completion_tokens`, no lleva
`temperature` y el de Kimi no cambia. Paso a paso y comparativa en
`docs/LABORATORIO_MODELOS.md`.

## La referencia no es la verdad (2026-10-29, Plataforma 0.63.02)

Primera corrida real de SDN con los cuatro GPT y Claude Haiku 4.5 de
referencia. La tabla línea por línea pintó de rojo a los cuatro GPT en tres
renglones donde los cuatro decían LO MISMO entre sí: «ADICIONAL POR
JEFATURA» 4.580,00 contra 4.590,00 de Haiku, «SEGURO FAMILIAR» código 309-004
y -16,50 contra 309-001 y -15,50, y «APORTE PERSONAL I.N.S.S.J.Y.P.» como
`pami` contra `jubilacion` de Haiku --y el INSSJyP ES el PAMI, así que ahí la
equivocada era la referencia sin lugar a dudas--. Y el título universitario
salía como DOS filas con «no la leyó» en todas: Haiku leyó «125-001 TITULO
UNIV/TERCER LAUDO(15/91» y los GPT «126-001 TITULO UNIV/TERC.LAUDO15/91» (el
código real del recibo es 126-001, dice SDN). Código Y descripción distintos:
ni la pasada por código ni la por descripción la emparejaban.

Dos cambios, los dos en el comparador y no en el prompt:

- **Tercera pasada de emparejado** (`extractor.comparar_lineas`): lo que
  sobró después de código y descripción se empareja por sección + importe en
  valor absoluto, solo si la pareja es única de los dos lados (dos líneas de
  563,00 entre los haberes no se adivinan). La línea del título cae en una
  fila y la celda dice «código 126-001».
- **La referencia sola** (`ref_sola` por fila y `contra_referencia` en el
  total; `campos_contra_referencia` para el resumen): cuando los demás --dos o
  más-- coinciden entre sí y la referencia se aparta (o no leyó la línea),
  la fila se marca y los demás van en ámbar, no en rojo; la celda de la
  referencia dice «los demás coinciden». El análisis suma la línea «Ojo con
  la referencia: … lo más probable es que la lectura equivocada sea la de la
  referencia». Con dos modelos no hay mayoría posible y nada se marca.

**Qué hace la app real con un código mal leído** (pregunta de SDN): la app
no «chequea» el código contra el importe. `validador.matchear_lineas` busca
el concepto por código exacto, después por nombre o alias normalizado y, si
no, por la categoría universal que la IA le puso a la línea. Un «125-001» que
no está en el catálogo cae a la descripción; si esa también vino distinta,
la línea queda como concepto desconocido (pendiente de revisión en
Conceptos) y no se valida contra ninguna fórmula, pero sigue sumando al
bruto por su sección. Es decir: un dígito mal leído en el código de un haber
no cambia la aritmética del recibo, pero sí deja ese concepto sin controlar.

**La referencia es el modelo de producción** (misma tarde). Yo había
escrito «poné de referencia a Sonnet 4.6, que es el de producción» y SDN lo
corrigió: producción no es un modelo fijo, es el que plataforma elige en Uso
de IA → Modelos (`db.modelo_ia("recibos")`; Sonnet 4.6 es solo el default
del extractor). Así que el laboratorio ahora lo pregunta: el catálogo trae
`produccion`, la pantalla lo marca «producción hoy» y lo tilda de entrada,
y el servidor lo pone primero en la corrida para que sea la referencia
aunque en la lista esté detrás de otro. Si no se lo elige, la referencia
sigue siendo el primero que contesta.

**«El que más se aparta» contaba mal** (misma noche, Plataforma 0.63.03).
SDN: «¿por qué dice que Luna se apartó más? El único que veo es el PAMI en
Qwen». Dos causas: la línea miraba solo los campos del resumen (período,
totales, cantidad de líneas, CUIT), no la tabla línea por línea, así que la
clasificación distinta de Qwen no contaba; y en empate `min()` devolvía el
primero de la lista, que era Luna. Ahora el apartamiento de cada modelo son
los campos del resumen distintos MÁS las líneas leídas distinto (sin contar
las filas donde la que se aparta es la referencia); si nadie se aparta no se
nombra a ninguno, y en empate se nombran todos.

**«Qué implica» habla solo del impacto en el sistema** (misma noche). SDN:
«no quiero un análisis de precios, solo quiero cómo impacta en el sistema la
diferencia, y si no impacta, nada». La primera línea es ahora el veredicto:
«Impacto en el sistema: NINGUNO» cuando las lecturas darían la misma
validación (mismos totales, período, CUIL/CUIT y líneas clasificadas igual;
Confianza y Formato no cuentan, y el signo tampoco), o «SÍ» seguido de qué
cambiaría: un total distinto valida los aportes contra otro número, el
período manda topes y grilla, un CUIL/CUIT cambia de quién es el recibo, y
cada línea distinta se nombra por código porque toca la cuota, el tope del
2 % o la base. La línea de costo y tiempo se fue del análisis (siguen en la
tabla de arriba, que es donde se comparan).

## Las fotos de los modelos, también en color (2026-10-29, Trabajador 0.56.01, Admin 0.76.01, Plataforma 0.64.01)

**El pedido.** Desde el bloque 2 de PLAN_TEMAS.md (D5) la biblioteca de
fotos guardaba una sola versión de cada foto: la normalizada, en escala de
grises con niveles y brillo parejos, y el color se lo ponía el modelo al
mostrarla (duotono en Laguna, screen + marfil en Noticiero). Los sindicatos
pidieron poder verlas también en color, "a veces". Como punto intermedio,
SDN definió que el sindicato elija en su menú entre **Normalizada** en una
punta, **Full color** en la otra, y **25 / 50 / 75 % de saturación** en el
medio, dentro de la gama de colores ya elegida.

**Qué se guarda.** `fotos_tema.normalizar` devuelve ahora dos versiones del
mismo archivo: la normalizada de siempre y la **original en color**, solo
orientada (EXIF) y acotada al mismo lado largo, en webp (`CALIDAD_COLOR`
85). Las dos salen del mismo achique, así miden exactamente lo mismo y el
punto de interés vale para ambas. `FotoTema.datos_color` / `mime_color`
(migración `b7c9d1e3f5a2`); NULL = foto subida antes, solo en gris. No se
guardan los bytes crudos que subió la persona: la foto en color está ahí
para usarla en el diseño, y una original de 8 MB por foto en la base no
servía para eso.

**Cómo se funde.** El nivel no es un filtro de saturación sobre la foto en
color: a 0 % la pantalla tiene que verse exactamente como hasta hoy (la
normalizada con el tinte del modelo), y un `filter: saturate()` sobre la
original no da eso. Lo que hace la portada es poner la **original en color
encima de la normalizada, con la opacidad del nivel** (`--foto-sat`, clase
`foto-color`, sin filtro ni `mix-blend-mode`): a 25 % domina el tinte del
modelo y asoma el color real, a 100 % se ve la original tal cual (y la
normalizada ni se pide). Los velos de cada modelo siguen arriba (el marfil
de Noticiero la sigue multiplicando), así que el color queda en la gama del
modelo. Una regla por hoja en las cuatro de tema (`laguna-portada`,
`noticiero-portada`, `laguna-panel-portada`, `noticiero-panel-portada`) y
el mismo bloque en las tres portadas (afiliado, empresa, panel). Verificado
con capturas en los dos modelos a 0, 50 y 100 %.

**Dónde se elige.** En la pestaña Apariencia del Super Admin, debajo de las
fotos de cada modelo: «Color de la foto», cinco pastillas
(`fotos_tema.SATURACIONES`), guardadas en `Sindicato.saturacion_fotos`
(`{"laguna": 0, "noticiero": 50}`) por `db.elegir_saturacion_foto`; un
valor fuera del catálogo rechaza el formulario entero, como el resto de la
pestaña, y un valor sucio en la base vale el por defecto (0). Las
miniaturas de la pestaña se pintan con la misma fusión (`--ap-sat`), así lo
que se elige se ve antes de guardar. Es un ajuste del sindicato por
modelo, no por foto: vale para la foto que tenga de portada. Si esa foto
no tiene versión en color, la portada la muestra normalizada
(`_url_foto_portada` devuelve `saturacion` 0 y `url_color` None) y la
pestaña lo avisa junto al selector.

**Las fotos de antes.** En Fotos de `/plataforma` cada una lleva el chip
«Solo en gris» si no tiene color, el editor deja «Ver la versión en color»
cuando la tiene y **«Volver a subir el archivo»** (`POST
/plataforma/fotos-tema/{id}/archivo`, `db.reemplazar_archivo_foto_tema`):
cambian las dos versiones y el tamaño, quedan el id, el foco, la
descripción, la publicación y la disponibilidad, así los sindicatos que ya
la eligieron no tienen que volver a elegirla. La versión en color se sirve
en `GET /foto-tema/{id}/color` con la misma puerta que la normalizada (un
borrador solo lo ve plataforma) y su propio sello `?v=`.

Tests: `test_fotos_tema.py` (las dos versiones, el catálogo, la ruta y la
reposición), `test_apariencia_panel.py` (guardar el nivel, lo que recibe la
portada, la foto sin color, el rechazo), `test_biblioteca_fotos_pantalla.py`.

## Las fotos de noticias y beneficios, en gris o en color (2026-10-29, Trabajador 0.57.01, Admin 0.77.01)

Lo mismo que la foto de portada de los modelos, pedido por SDN el mismo
día, para las fotos que el sindicato pone en sus Noticias y Beneficios. La
diferencia de partida: esas imágenes ya se guardaban en color (son
contenido, entran por el alta de la noticia o del beneficio) y el modelo
las pasaba a gris con CSS en la nota de tapa y en el carrusel de la
portada; no existía la versión normalizada.

**Qué se guarda.** `fotos_tema.normalizar_imagen` es la normalizada de
siempre (gris, niveles, brillo, webp) sin exigir el tamaño mínimo de la
biblioteca, porque una foto de noticia puede ser chica. Va en
`Noticia.imagen1_norm` / `imagen2_norm` y `Beneficio.imagen_norm`
(migración `c8d0e2f4a6b3`): se calcula al subir la imagen (alta y
edición, `db.normalizada_o_none`) y, **en las de antes, la primera vez
que se pide** (`db.imagen_normalizada`: calcula, guarda y sirve). No hay
que reponer nada a mano. Una imagen que no se puede leer se sirve en
color tal cual, sin 500, y la hoja del modelo la pasa a gris como hasta
hoy. Rutas `GET /noticia-imagen/{id}/{n}/normalizada` y
`GET /beneficio-imagen/{id}/normalizada`, públicas como las originales.

**Dónde se elige y dónde se ve.** En Apariencia, debajo del selector de
la foto de portada de cada modelo, «Color de las fotos de noticias y
beneficios» con las mismas cinco pastillas, guardado por modelo en
`Sindicato.saturacion_publicaciones` (`db.elegir_saturacion_publicaciones`,
mismo validador y mismo rechazo entero del formulario). Vale para la nota
de tapa y el carrusel de la portada del afiliado: la normalizada abajo y
la original en color encima con la opacidad del nivel (`img.foto-color`
en `.pt-tapa-foto` y `.car-sl`, en Laguna y Noticiero). **Al abrir una
noticia o un beneficio la foto se ve siempre tal cual se subió**: ahí es
contenido que la persona quiere mirar, no ambiente; lo mismo las
miniaturas de Novedades en `/app`, que los modelos ya mostraban en color.
El nivel por defecto es 0, así que la portada ahora muestra la normalizada
de verdad (niveles y brillo parejos) donde antes mostraba la de color con
un `grayscale(1)`: el cambio es leve y es el que pide el diseño de los
modelos. Verificado con capturas en los dos modelos a 0, 50 y 100 %.

Tests: `test_publicaciones_color.py`; `test_noticias.py` y
`test_beneficios.py` miran ahora la normalizada en la portada;
`test_rutas_sin_sesion.py` y `test_regularizar_cuit.py` con las rutas y la
columna nuevas declaradas.

## Dos PDF a la vez tumbaban el servidor (2026-11-02, Trabajador 0.57.02)

Lo encontró la primera prueba local de los recursos del plan de La Bancaria
(`PLAN_PRUEBAS_BANCARIA.md` §7, en la rama `claude/busy-fermi-pvxggf`): con `carga/probar_lote_bancaria.py
(`PLAN_PRUEBAS_BANCARIA.md` §7): con `carga/probar_lote_bancaria.py
--paralelo 8` contra un uvicorn con `ENMASCARADO=activo`, el proceso murió dos
veces sin dejar traceback, solo `double free or corruption` de glibc.

**Causa.** `/api/leer` y `/api/aportes` corren `preparacion.preparar` en el
threadpool (`run_in_threadpool`), y el enmascarado de un PDF digital usa
`pypdfium2` (`lectores.palabras_pdf`, `imagen_pdf`, `imagenes_pdf`). PDFium no
admite uso simultáneo desde varios hilos: dos PDF en el mismo worker al mismo
tiempo corrompen su memoria. Aislado, ocho hilos leyendo PDF dieron una
corrida colgada y dos caídas en tres. Las fotos van por Tesseract, que ya
tenía su propio cupo, y por eso el test de carga de septiembre (solo JPG)
nunca lo vio. Pruebas y Demo corren con el enmascarado activo desde
2026-09-24 y 2026-10-23: el riesgo estaba en los dos.

**Corrección.** Un `threading.Lock` de módulo (`lectores._candado_pdf`) que
envuelve TODO uso de pypdfium2: abrir, leer, dibujar y cerrar. Lo que sale de
ahí son copias (palabras y imágenes PIL), así que nada de PDFium vive fuera
del candado. Cuesta poco: ~33 ms por recibo entre leer y dibujar, y la espera
cuenta dentro del presupuesto del enmascarado como cualquier otra. Un módulo
nuevo que use pypdfium2 tiene que tomar el mismo candado.

**Verificado.** `test_lectores.py::test_pdf_desde_varios_hilos_a_la_vez_no_tumba_el_proceso`
(8 hilos × 25 lecturas; sin el candado el proceso del test se cae), 320
lecturas en 8 hilos sin caída, y 5 corridas de 60 recibos con 8 en paralelo
contra el servidor local: 300 subidas, 0 errores (antes se caía en 2 de 5).

**Complemento (2026-11-03, Trabajador 0.57.03).** Una segunda sesión había
llegado al mismo arreglo en paralelo y se integró encima: (1) lo que se crea
adentro del candado (página, texto de la página, bitmap del render) se CIERRA
adentro, para que su destructor de C no corra después en el hilo y el
momento que elija el recolector, fuera del candado; el candado pasó a
`RLock` porque `_palabras_pagina` corre dentro de `palabras_pdf`. No se pudo
hacer caer la versión anterior por ese camino (4 corridas de 8 hilos con
`gc.collect()` forzado), así que es defensa, no la corrección de un caso
visto. (2) El test de hilos corre en un proceso APARTE: sin el candado se
cae ese test y no toda la suite; lee los diez recibos de
`docs/recibos-bancaria-prueba/` más el ficticio, con palabras, cajas e
imágenes iguales a las de leer de a uno. (3) Dos guardas con `ast`: ningún
otro módulo de la app importa pypdfium2 (`extractor.py` y `rag.py` usan
`pdf2image`, que corre poppler en un proceso aparte, y `pypdf`, Python puro;
`mapa_funcional.py` solo lo nombra), y toda función de `lectores.py` que abre
un `PdfDocument` lo hace dentro de `with _candado_pdf`. Medido: ~29 ms por
recibo con y sin candado; tomarlo sin competencia, ~0,2 µs.

## Los recibos de bancos nuevos se validaban mal (2026-11-03, Trabajador 0.57.04)

Lo encontró la prueba piloto del lote bancario en Pruebas (10 recibos al azar
con Sonnet 5.5, `PLAN_PRUEBAS_BANCARIA.md` §5 bis en la rama
`claude/busy-fermi-pvxggf`): la IA leyó bien los 10 y la app dio los 10 con
diferencias. Dos causas en la app; la tercera era del lote (aportes calculados
sin el tope, que la app marca bien).

**1. La cuota de un banco nuevo no se vinculaba con la regla del sindicato.**
La IA etiqueta la línea «Cuota sindical Asoc. Bancaria 2%» como
`cuota_sindical`, y `CATEGORIAS_UNIVERSALES` la mandaba al código
`CUOTA_SINDICAL`, que ningún sindicato tiene por defecto (los universales que
se siembran son jubilación, PAMI y obra social). La Bancaria la llama `CUOTA`.
El concepto del banco nacía sin `codigo_generico` y la regla `CUOTA` decía «El
recibo no incluye 'Asoc Bancaria'» en todos los recibos. Ahora
`validador.generico_de_categoria` busca el genérico por el código universal y,
para la cuota, si no está, el genérico marcado `categoria_sindical =
"afiliacion"` (si hay uno solo). Lo usan el alta de conceptos nuevos de
`/api/validar`, la sugerencia de Aprendizaje y `matchear_lineas`, que además
valida contra la regla del genérico un concepto del banco todavía pendiente y
sin vincular (marcado `chequeo_automatico`): así los conceptos que ya quedaron
mal creados en Pruebas también se arreglan sin tocar la base. **Resguardo**:
para la IA, el aporte solidario de convenio (el del no afiliado) también es
«un aporte al gremio»; si el sindicato tiene cargado un genérico de convenio
además del de afiliación, la etiqueta no alcanza y no se elige ninguno (la
línea queda pendiente para que el sindicato la confirme en Conceptos).

**El texto de la cuota que falta** (decisión de SDN, 2026-11-03): la regla de
la cuota se le sigue exigiendo a todos, también al no afiliado, pero el
recibo ya no dice «El recibo no incluye 'Asoc Bancaria'» sino «Sin cuota de
aporte sindical.» o, si trae aporte solidario (concepto de convenio o
«solidari» en el nombre), «Con aporte solidario, sin cuota de aporte
sindical.» (`validador.detalle_cuota_faltante`; la discrepancia lleva además
`cuota_sindical` y `aporte_solidario`). Las demás reglas conservan su texto.

**2. Códigos provisorios que chocaban.** Un recibo sin códigos (Galicia) recibe
un código inventado por concepto: eran las 12 primeras letras del nombre, y
«Antigüedad (16 años)» y «Antigüedad (24 años)» daban los dos `NUEVO-ANTIGUEDAD
(`. El segundo no se creaba porque "ya existía", la línea no encajaba con
ninguno y salía de la suma de haberes (en el recibo de Galicia del piloto,
$3.877.810,84 contra $4.258.348,65 impresos). Ahora `validador.codigo_provisorio`
saca lo que va entre paréntesis y los números (`NUEVO-ANTIGUEDAD`, hasta 24
letras), y una línea sin código también se busca por ese código.

**Verificado** con el catálogo y las reglas reales de La Bancaria en Pruebas,
sobre los 10 recibos del piloto tal como los leyó la IA: antes 10 con
diferencias; ahora 5 OK y 5 con diferencias solo por los aportes sin tope.
Tests: `test_conceptos_bancos.py`.

## Lo no remunerativo impreso entre los haberes sumaba a los aportes (2026-11-03, Trabajador 0.57.05)

Segunda tirada del lote bancario en Pruebas (20 recibos al azar con Sonnet 5.5,
ya con la corrección de la cuota): 19 de 20 dieron lo esperado. El que no,
`galicia/27425555478_2026-07.pdf`, esperaba una jubilación de $473.380,02 y la
correcta (la del recibo) es $460.180,02: la app sumaba a la base los $120.000
de «Compensación no remunerativa».

**Causa.** Galicia imprime esa línea en la columna de HABERES (no tiene
columna aparte para lo no remunerativo). La primera vez que la IA la vio la
ubicó entre los haberes, y el concepto se dio de alta como remunerativo; desde
entonces `_es_remunerativa` creía al concepto aunque estuviera pendiente de
revisión, y aunque en otro recibo la IA la hubiera puesto entre los no
remunerativos.

**Corrección.** Para un concepto PENDIENTE de revisión mandan el recibo: no
suma a la base si la línea está entre los no remunerativos o si su nombre dice
que no es remunerativa (`validador.dice_no_remunerativo`: «no remunerativ»,
«no rem.», «no remun»). Un concepto ya revisado por el sindicato sigue
mandando. Y un concepto nuevo con ese nombre nace no remunerativo.

**Verificado** con el catálogo actual de La Bancaria en Pruebas sobre los 30
recibos de las dos tiradas, tal como los leyó la IA: 30 de 30 dan lo esperado
(17 OK y 13 con diferencias, todas por aportes sin tope, que es un error real
de esos recibos del lote). Tests en `test_conceptos_bancos.py`.

## Las pruebas de exactitud, publicadas en Tests de /entornos (2026-11-03, Plataforma 0.65.01)

Pedido de SDN: que las pruebas del lote bancario (recibos reales leídos por la
IA y validados por la app) queden registradas donde ya están las de carga, la
pestaña «Tests en Pruebas» de `/entornos`. La tabla `TestCarga` y la ruta
`POST /entornos/tests/publicar` (PIN o pase de la landing) ya existían; se
sumó un cuarto tipo, **`exactitud`**, sin migración (tipo y parámetros son
libres): `resumen` lleva un recibo por fila (archivo, esperado, lo que dio,
acierto, si la lectura fue exacta, segundos y, si hubo una corrección después,
cómo da con ella) y los parámetros, la configuración (entorno, modelo,
semilla), los totales y las **causas con su origen** (la app, los recibos de
prueba o la configuración del sindicato). La página de detalle tiene su propia
vista para este tipo y no muestra el objetivo ni el glosario de carga. La lista
muestra el nombre de cada test en vez del tipo. Lo publica
`carga/publicar_exactitud.py` (rama del plan de pruebas). Test en
`test_tests_carga.py`.

## El PIN por defecto todavía publicaba y borraba Tests (2026-11-04, Plataforma 0.65.02)

Al publicar las pruebas de exactitud se vio que `POST /entornos/tests/publicar`
y `POST /entornos/tests/borrar-todo` aceptaban el PIN en el header
`X-Pin-Entornos` aunque el ingreso con PIN está apagado desde R1, y que Pruebas
usa el PIN por defecto, escrito en el repositorio. Ahora el header vale solo si
el PIN de la landing está habilitado (`main._pin_de_script`); sin eso, esas dos
rutas piden la sesión nominal como el resto de la landing. Los scripts que
publican (`carga/publicar.py`, `publicar_experimentos.py`,
`publicar_exactitud.py`) necesitan, para correr, que se prenda el PIN con un
valor propio, o publicar con sesión. XSK H-0023.

## Las pruebas de exactitud, con tiempo, modelo y costo por recibo (2026-11-04, Plataforma 0.65.03)

Pedido de SDN: al reporte le faltaban el tiempo, el modelo y el costo de cada
recibo. La tabla «Recibo por recibo» de la página de detalle suma las columnas
Modelo y Costo (US$), con los tokens al pasar el mouse, y «En números» el
modelo que leyó, el costo total y el costo por recibo. El costo real está solo
en la base de Pruebas (`UsoIA`, con el precio congelado en la fila), así que la
publicación pasa a hacerse ADENTRO de Pruebas: `carga/publicar_exactitud.py
--directo --si` en el Shell de Render lee `carga/exactitud_pagos.json` (lo arma
`--exportar` desde la rama del plan, con el lote extraído), le asigna a cada
recibo su lectura de `UsoIA` (por CUIL y por la ventana de la corrida; si las
cuentas no cierran, no inventa: deja el estimado y lo dice) y reemplaza en la
lista las pruebas de exactitud con el mismo nombre. No usa el PIN (XSK H-0023).

## El Día del Bancario, no remunerativo desde el catálogo (2026-11-04)

Tercera tirada del lote bancario en Pruebas (40 recibos al azar, de a 2 a la
vez, Sonnet 5.5): lectura 40 de 40 exacta, sin errores con dos lecturas
simultáneas, y 39 de 40 dieron lo esperado. El que no: Nación imprime «DÍA DEL
BANCARIO $ 185.000» entre los haberes, su concepto se dio de alta remunerativo y
la app sumaba esos $ 185.000 a la base de los aportes. Es no remunerativo por el
acta de 2020. No es un defecto del validador (el catálogo manda una vez
revisado) sino del catálogo: `cargar_bancaria.py` ahora siembra el concepto
general «Día del Bancario» no remunerativo, con el que encaja por nombre la
línea de cualquier banco nuevo. En La Bancaria de Pruebas hay que corregirlo a
mano en Conceptos (el concepto `060` de Nación, CUIT 30500010912, a no
remunerativo, y el general nuevo). Con eso, los 40 dan lo esperado. Además,
`carga/publicar_exactitud.py` publica también esta cuarta prueba.

## El CUIL impreso con el dígito verificador mal: se acepta y se avisa (2026-11-04, Trabajador 0.58.01)

En la tirada de 40 del lote bancario, Nación imprimió 27-34070910-0 en vez de
27-34070910-7. Con el tapado activo la app lo aceptaba como propio sin decir
nada (el tapado da el CUIL por el de la sesión y al rearmar se pierde lo
impreso); con el tapado apagado, en cambio, lo cortaba como E-RECIBO-04. SDN
decidió: **se acepta y se avisa**. `validador.cuil_impreso_con_error`: diez
dígitos iguales a los de la sesión y un verificador que no cumple el módulo 11
(un CUIL inválido no es de nadie, así que no es otra persona). `/api/leer` toma
lo impreso antes de rearmar (lo que leyó la IA y las cajas de CUIL del tapado)
y lo deja en `recibo.cuil_impreso_invalido`; `validar` agrega la alerta
`cuil_impreso_invalido` («Tu recibo trae el CUIL mal impreso: dice … y el tuyo
es …»), y `cuiles_distintos` ya no lo cuenta como ajeno en ningún camino. Tests:
`test_cuil_impreso.py`.

## Rendimiento con el lote de La Bancaria: la base mandaba bytes que nadie usaba (2026-11-05, Trabajador 0.58.03, Admin 0.77.03)

Etapa de rendimiento de `PLAN_PRUEBAS_BANCARIA.md` (sección R), hecha por Code con
SDN el 4 y 5 de noviembre contra Pruebas. El Test 4 (`carga/k6/test4_bancaria.js`)
sube recibos bancarios en ráfagas de 2, 5, 10, 20 y 40 a la vez mientras 200
lectores navegan la app. La conclusión, después de seis horas y once corridas:
**no faltaba máquina, sobraban bytes**. La app leía de la base columnas de imágenes
(logos, fotos, contrato) que ninguna pantalla mostraba, y con 200 personas eso
saturaba las conexiones del pool y la red entre la app y Postgres. Las dos
correcciones (PR #203 y #204) no tocan CPU ni planes: dejan de traer lo que no se usa.

### Preparación

- `MOCK_EXTRACTOR=1` y `MOCK_EXTRACTOR_LATENCIA=8` en Pruebas: la lectura simula a
  Sonnet 5.5 (8 s) sin gastar créditos; lo que se mide es la app, no la API.
- 45 afiliados del lote de La Bancaria, con clave = los seis primeros dígitos del CUIL.
- k6 v0.54 corrido desde la sesión de Code. Tres defectos del guion, encontrados
  en las primeras pruebas y corregidos antes de medir nada:
  - k6 vacía las cookies en cada iteración: la segunda subida de un lector
    salía sin sesión (E-SESION-02). Se arregló con `noCookiesReset`.
  - k6 guardaba cada HTML en memoria y murió a 14 GB con 200 lectores:
    `discardResponseBodies`.
  - Cada lector se logueaba cada 10 s (~20 logins por segundo, cada uno de 0,5 a
    1 s de CPU por el PBKDF2 de 600k iteraciones): medía el login, no la
    navegación. Ahora entra **una vez por VU**.

### Cómo se encontró

1. **Fase 1, Intermedio** (web 2c-4g con 2 workers, base 2c-4g), ráfagas con 200
   lectores: NO APROBADO. CPU del web al 200 % de 200, subidas de 24 a 33 s típico,
   27 % de 503 y 6 % de 502. La corrida quedó incompleta: el generador murió a
   los 13 minutos (carpeta `fase1_intermedio_rafagas_INCOMPLETA`). Se pasó al
   arranque real previsto para el día de cobro.
2. **Fase 2, arranque real** (web 4c-8g × 2 instancias con 4 workers c/u, base
   4c-16g). Con el cupo de conexiones de siempre (5+5 por worker, 80 en total) el
   pool quedó clavado: 20 % de 503 (E-SERVIDOR-01, pool agotado) y pantallas de
   6,8 s típico y 12,8 s el peor 5 %. Se subió el cupo a 15+10 por worker (200
   conexiones): 10 % de 503, pero las conexiones llegaron otra vez al tope y las
   pantallas empeoraron (4,5 s y 32 s). Más conexiones no era la respuesta.
3. **Diagnósticos con solo lectores** (`diag1` a `diag5`): sin subidas, la navegación
   sola era igual de lenta; con login único, igual (descartaba el PBKDF2 como causa).
   `pg_stat_activity` muestreado desde un Job de Render mostró 100 o más
   conexiones «idle in transaction» y la consulta de noticias esperando 8,5 s para
   **escribirle al cliente** (`ClientWrite`): la base tenía el resultado y no
   podía entregarlo. Las listas de noticias y beneficios traían las imágenes
   completas (37 noticias y 10 beneficios en La Bancaria: unos 3 MB más la copia
   normalizada, 4,4 MB por pedido, en cada portada y cada Novedades). → **PR #203**.
4. **Después de #203**: p50 de pantallas 0,6 s, pero p95 de 18 a 20 s y 4 a 7 % de
   503. Se descartó, en orden: el generador (un Job de Render como generador, dentro
   del mismo centro de datos y sin el proxy de la sesión, dio lo mismo,
   `fase2e_job_render_rafagas_2`, con k6 limitado con `GOMEMLIMIT=1500MiB` porque
   el primer intento murió a 8 GiB); el tapado de datos (enmascarado), medido en la
   base: 219 ms por PDF y 506 ms por foto, no explica nada. Quedaba lo que se
   volvía a leer en cada pantalla: el logo de La Bancaria pesa **996 KB** (el de
   SMATA 1,1 MB) y la fila del sindicato (logo + firma + contrato, 1,2 MB) se leía
   entera con cada `s.get(Sindicato, id)`, tres o cuatro veces por portada
   (`marca_sindicato`, `modulos_habilitados`, `apariencia_de`, `permisos_efectivos`,
   `sindicatos_de_cuil`, `_nivel_color_de`). Igual con las fotos de perfil (se
   traían enteras para un `bool()`) y las fotos de los modelos (enteras para un
   `len()`). → **PR #204**.

### Qué se cambió

- **#203** (`fix/portada-sin-imagenes`): `noticias_del_sindicato` y
  `beneficios_del_sindicato` van con `defer()` de las columnas `*_datos` / `*_norm` y
  preguntan por la imagen en SQL (`octet_length(...) > 0`). `test_listas_sin_imagenes.py`
  captura el SELECT y falla si viaja una columna de bytes.
- **#204**: **todas las columnas `LargeBinary` de todos los modelos quedan diferidas
  a nivel del mapeo** (`db._diferir_columnas_de_bytes`, evento `before_configured`):
  una fila se trae sin ellas y se cargan solas si el código las lee adentro de la
  sesión (las rutas que sirven cada imagen no cambian). Donde el atributo se leía
  fuera de la sesión o solo para medirlo, ahora lo calcula SQL: `marca_sindicato`
  (`logo_v` y `firma_v` con `octet_length`), `tiene_foto_trabajador` (nuevo),
  `_foto_dict`, `sindicatos_del_operador`, `foto_tema` (con `undefer`, es la que
  sirve la foto) y `/plataforma` (`logo_v` y `tiene_contrato`).
  `test_paginas_sin_bytes.py` arma un sindicato con logo de 1 MB, firma, contrato,
  foto de perfil, noticia y beneficio con imágenes, captura todo el SQL de
  `/app/inicio`, `/app`, `/app/notificaciones`, `/api/tu-dia`, `/admin/inicio` y
  `/admin` y falla si una columna de bytes viaja en un SELECT (contar con
  `octet_length` o preguntar `IS NOT NULL` sí vale).

Lección para el resto del código: **un modelo con columnas de bytes no se lee
entero por defecto**. Una columna binaria nueva queda diferida sola, pero quien la
use fuera de la sesión tiene que pedirla (`undefer`) o medirla en SQL.

### Corridas

Todas contra Pruebas, con 200 lectores, `MOCK_EXTRACTOR_LATENCIA=8`. Carpetas en
`carga/log/rendimiento_bancaria/`. Los «—» son datos no registrados en el resumen de
la corrida; las pantallas se miden con el p50 y p95 de los lectores.

| Corrida | Configuración | Pantallas p50 / p95 | Subidas p50 / p95 | % 503 | CPU web | Conexiones |
|---|---|---|---|---|---|---|
| fase 1 (incompleta) | Intermedio: web 2c-4g, 2 workers; base 2c-4g | — | 24–33 s típico | 27 % (+ 6 % 502) | 200 % de 200 | — |
| fase 2 | Arranque real: web 4c-8g × 2 (4 workers c/u), base 4c-16g, cupo 5+5 | — / 12,0 s (típico 6,8 s) | 14,4–19,6 s / 20,0–26,5 s | 20 % de las peticiones (5.225 503) | — | 80 justas, clavadas |
| fase 2b | ídem, cupo 15+10 | — / 31,9 s (típico 4,5 s) | 8,7–16,3 s / 21,8–36,2 s | 10 % (1.860 503) | — | al tope otra vez (200) |
| diag 1 y 2 | solo lectores, con y sin login único | — / 26 s | sin subidas | 582 y 681 503 | — | clavadas |
| diag 3 | solo lectores + muestreo `pg_stat_activity` | — / 32,5 s | sin subidas | 536 503 | — | 100+ «idle in transaction» |
| fase 2c (tras #203) | ídem 2b, listas sin imágenes | 0,6 s / 21,2 s | 8,7–9,3 s / 17,4–34,6 s | 4–7 % (1.705 503) | 38 % (antes de #203) | — |
| fase 2e (Job de Render como generador) | ídem 2c | 0,6 s / 17,7 s | 8,7–12,3 s / 16,7–26,1 s | 4,4 % (1.197 503) | — | — |
| diag 5 (tras #203, solo lectores) | sin subidas | — / 10,9 s | sin subidas | 2,6 % (207 503) | — | — |
| fase 2f (tras #204 y #205) | ídem 2c, bytes diferidos | 180 ms / 299 ms (p99 678 ms) | 8,5–8,9 s / 8,7–9,4 s (1.610 subidas) | 0 % (0 de 503, 0 de 500) | 496 % de 800 (base 77 % de 400) | 152 |
| día de cobro (tras #206) | arranque real, 400 lectores + 20 subiendo, 10 min | 196 ms / 470 ms (p99 737 ms) | 8,6 s / 9,3 s (1.400 subidas) | 0 % (0/0/0; 102.132 pedidos) | 645 % de 800 (base 147 % de 400) | 102 |

Notas de lectura: la fase 2 reportó 9 respuestas 500 y la 2b 6; desde #203 no hubo
ninguna. Ninguna corrida tuvo E-RECIBO-04 (la pertenencia del recibo se cumplió
siempre). En la fase 2 la CPU del web fue del 38 % y la de la base del 30 % con las
conexiones ya clavadas, que fue lo que mostró que el cuello no era de máquina.

### Pendiente al momento de escribir

- Corrida de ráfagas tras #204 (fase 2f) para confirmar que el p95 de las pantallas
  baja de los 18–20 s.
- Día de cobro (carga sostenida), cambio de plan en caliente y el cierre: volver
  los planes de Render y las variables (`MOCK_EXTRACTOR*`, cupos de conexiones) a
  su valor de siempre.
- Ítem nuevo de `BACKLOG.md`: **tope de peso para logos e imágenes al subirlas**
  (pedido de SDN; el logo de La Bancaria pesa 996 KB y ninguno necesita eso).
  Con #204 dejaron de costar por pedido, pero seguían siendo bytes de más.

### Después de las correcciones: ráfagas y día de cobro, aprobados

- **#205** (`fix/adjuntos-sin-bytes`): quince puntos con el mismo N+1 de adjuntos
  (notificaciones, trámites, noticias, beneficios, contrato, miniatura) preguntaban
  «¿tiene adjunto?» leyendo los bytes; ahora se pregunta por su largo en SQL. El QA
  no encontró ninguna lectura de bytes fuera de sesión.
- **Ráfagas, corrida 2f** (200 lectores, arranque real): subidas p50 8,5 a 8,9 s y
  p95 8,7 a 9,4 s; lectores p50 180 ms, p95 299 ms, p99 678 ms; falla 0,01 %; 0 de
  503 y 0 de 500; CPU del web 496 % de 800, base 77 % de 400, 152 conexiones;
  1.610 subidas (contra 1.036 antes). Quedó el login: p50 4,2 s y p95 7,7 s.
- **Decisión de SDN: PBKDF2 de 600.000 a 300.000 vueltas** con rehash al próximo
  login exitoso en los cuatro ingresos (**PR #206**; H-0009 sigue Solucionado).
  Argumentos: 600k costaban entre 0,6 y 1 s de CPU por login; 300k sigue 30 veces
  sobre el mínimo de NIST y a la mitad de la guía OWASP 2023; lo que protege de
  verdad es el largo de la clave más el freno por IP.
- **Día de cobro** (`fase3_produccion_x2_dia_de_cobro`, 400 lectores y 20 subiendo,
  10 minutos): 102.132 pedidos; lectores p50 196 ms, p95 470 ms, p99 737 ms, falla
  0 %; 1.400 subidas con p50 8,6 s y p95 9,3 s, 0 % de error; 0 de 503, 0 de 500 y
  0 de E-RECIBO-04; login p50 209 ms y p95 391 ms; CPU del web 645 % de 800, base
  147 % de 400, 102 conexiones. Todos los criterios del plan se cumplen.
- **Conclusión**: la configuración de arranque real (web 4c-8g × 2, base 4c-16g,
  US$ 550 por mes de lista) aguanta el día de cobro con las correcciones; sin
  ellas la misma máquina fallaba. **Decisión de SDN**: el cambio de plan en caliente
  no se prueba (nunca se haría en pleno pico); queda para una hora de carga baja o
  se descarta.

### El lote completo con IA real: 375 de 600

Test 20 de «Tests» en `/entornos` (los anteriores pasaron a 16–19). Se corrieron 400
recibos con Sonnet 5.5: **375 leídos**, 370 dieron lo esperado (98,7 %), 203 de 208
OK→OK, 167 de 167 con diferencias detectadas y 374 de 375 con lectura exacta.
Mediana 7,4 s y p95 10,4 s. Costo real **US$ 8,6551** (US$ 0,0231 por recibo; 6.041
tokens de entrada y 1.100 de salida en promedio). Proyección: a US$ 0,023 por
lectura, 5.000 recibos por mes cuestan unos US$ 115.

Los 25 últimos (Santander, JPG) y los 200 de Haiku 5.5 **no se leyeron**: la cuenta
de Anthropic llegó al tope de gasto del workspace («You have reached your specified
workspace API usage limits», hasta el 1/12 salvo que se suba el tope en la consola).
No se cobró ninguno. Los 5 fallos (Galicia y Nación: se esperaba «con diferencias» y
la app dijo OK) y la lectura inexacta de `bbva/20209792630_2025-10.pdf` quedan en
análisis; el informe va aparte en `docs/chat/2026-11-05-analisis-lote-375.md`
(pendiente, lo escribe otro agente). Herramientas: `probar_lote_bancaria.py` ganó
`--desde/--hasta` y `publicar_exactitud.py` marca la prueba `sin_recalculo`.
Registros en `carga/log/lote_bancaria/*sonnet-5-5-400*` y `carga/exactitud.json`.

### Estado final de Pruebas

Web 0.5c-512mb × 1 (un worker), base 0.1c-256mb, modelo de lectura Sonnet 5.5,
`MOCK_EXTRACTOR=0`, `DB_POOL_SIZE=15` y `DB_MAX_OVERFLOW=10` (quedaron),
`ENMASCARADO=activo`. Pendientes: subir el tope del workspace de Anthropic y
completar los 25 de Sonnet y los 200 de Haiku; topes de peso de logos e imágenes
(BACKLOG.md); cambio de plan en caliente (descartado por ahora).

### Cierre de la tanda: los 600 recibos con IA real y el modelo de lectura

Corrido el tope del workspace de Anthropic (Console → Settings → Workspaces →
Limits; vuelve solo el 1/12), se completó lo que había quedado afuera.
`carga/probar_lote_bancaria.py` leyó los 25 de Santander (JPG) que faltaban con
Sonnet 5.5 y los 200 de Haiku 5.5; todo queda en `carga/log/lote_bancaria/` y en
`carga/exactitud.json` (publicados en «Tests» de `/entornos`, el 20 y los
siguientes hasta el 28).

- **Sonnet 5.5, 400 recibos**: **399 de 400 con lectura exacta (99,8 %) y 395 de
  400 con el veredicto esperado (98,8 %)**. Mediana 7,9 s y p95 9,0 s en los 25
  últimos; 7,4 s y 10,4 s en los primeros 375. Costo **US$ 0,0231 por recibo sin
  caché de prompt y US$ 0,0178 con caché** (25 % menos).
- **Haiku 5.5, 200 recibos**: 196 de 200 con lectura exacta (98,0 %), 194 de 200
  con el veredicto esperado (97,0 %), **US$ 0,00137 por recibo** (12 veces menos).
  **No fue más rápido**: mediana 9,0 s y p95 10,8 s contra 7,4 s de Sonnet,
  porque razona y escribe más salida (2.057 tokens contra 1.050).
- **Decisión: Sonnet 5.5 queda como modelo de lectura de recibos**
  (`db.modelo_ia("recibos")` en Pruebas, elegido en `/plataforma`). Haiku cuesta
  una fracción, pero no ahorra tiempo, falla algo más (4 lecturas inexactas
  contra 1 de 400) y esa diferencia en un recibo real es una diferencia inventada
  contra un afiliado; el ahorro absoluto, a 5.000 recibos por mes, es de unos
  US$ 80. Si el costo llegara a pesar, Haiku se reevalúa con más recibos.
- **La corrida se cortó una vez** en el recibo 376 con «You have reached your
  specified workspace API usage limits» (error 400, la app lo mostró como
  `E-RECIBO-01`; no se cobró ninguno). Es el tope de gasto del workspace, no la
  cuenta. Queda en BACKLOG.md: un workspace de Anthropic por entorno, para que el
  tope de una prueba no corte producción.

### Los «no esperados»: configuración de Pruebas, casi todos

Los 5 recibos de Sonnet y los 6 de Haiku donde se esperaba «con diferencias» y la
app dijo OK **no son un defecto de la app ni de los recibos**: el informe
`docs/chat/2026-11-05-analisis-lote-375.md` los reprodujo sin IA con el motor del
repo (los 5 dan `CON_DISCREPANCIAS` con `tope_no_aplicado`) y la causa estaba en
la base de Pruebas, verificada después:

- La Bancaria en Pruebas tenía **tolerancia $ 5.000** en las fórmulas JUBILACION,
  PAMI y OBRASOCIAL; el repo dice **$ 1**. Una diferencia de $ 362 en la
  jubilación pasaba.
- El **tope de la seguridad social de 2026-03** estaba mal cargado: 4.542.082,15
  en la base contra 4.045.590,45 de `data/topes_ss.csv`. La tabla es
  solo-si-vacío (`db.sembrar_topes_si_vacio`) y editable en `/plataforma`, así que
  un valor tecleado a mano nunca se corrige solo.
- **Corregido** en el PR #211 (Admin 0.77.06, Plataforma 0.65.06). En la base de
  Pruebas, por Jobs de Render: las tolerancias de JUBILACION, PAMI y OBRASOCIAL
  pasaron de $ 5.000 a $ 1 y la de CUOTA (regla creada a mano el 2025-10-16) de
  $ 2.000 a $ 1; el tope de 2026-03 pasó de 4.542.082,15 a 4.045.590,45 (la única
  diferencia con `data/topes_ss.csv`). **No se pudo saber quién puso los 5.000**:
  ningún script del repo lo escribe y `/admin/formula` no deja bitácora. Código
  nuevo: `validador.TOLERANCIA_AVISO = 100` con aviso en la pestaña Reglas (en la
  fila y al guardar, no bloquea), `validador.diferencias_de_topes` y el chequeo 11
  de `chequeo.py` (topes contra el CSV y tolerancias altas, solo diagnóstico),
  `test_tolerancia_aviso.py`. Revalidados sin IA los 5 recibos con la
  configuración corregida: **los 5 dan CON_DISCREPANCIAS** (PAMI/OS y JUBILACION,
  por el tope), que es lo que el lote esperaba. Las filas ya guardadas en
  `ReciboVerificado` siguen como OK: no se hizo backfill, a propósito (no se
  reescribe lo guardado).
- **El caso 6** (`bbva/20209792630_2025-10`, lectura inexacta) **sí es de la app**:
  los descuentos impresos en positivo y fuera de la sección `descuentos` los
  contaba `validador.totales_leidos` como haberes. El veredicto salió bien igual;
  el cierre aritmético no. **Corregido** en el PR #212 (Trabajador 0.58.08, verificado contra Pruebas con el recibo real releído por la IA: lectura exacta y veredicto esperado):
  `validador._zona_leida` trata como descuento una línea con
  `tipo == "aporte_trabajador"`, importe positivo y sección distinta de
  `descuentos`; los reintegros y los aportes negativos siguen igual
  (`test_zona_descuentos_positivos.py`, 5 casos).

### Caché de prompt y la línea «Compensación no remunerativa»

`EXTRACTOR_CACHE=1` (PR #208, se lee en cada llamada; 0 = apagado) marca el prompt
fijo del extractor para la caché de Anthropic. `UsoIA` guarda
`tokens_cache_lectura` y `tokens_cache_escritura` (migración `d3e5f7a9b1c4`) y
`precios_ia` cobra 0,1× la lectura y 1,25× la escritura, así que el costo mostrado
es el real.

El A/B de 40 recibos con y sin caché mostró una diferencia en una sola línea,
«Compensación no remunerativa». Antes de culpar a la caché se midió el lector sin
tocar nada: **ya era no determinista** (29 de 40 lecturas iguales entre dos
corridas idénticas); la IA clasificaba esa línea como `otro` en 15 de 40, como
remuneración entre los haberes en 6 a 11 y entre los no remunerativos en 19 a 29.
Se escribió la regla en el `ESQUEMA` del extractor (línea «no remunerativa» →
`tipo=remuneracion`, `seccion=no_remunerativos`; `otro` nunca para un haber; PR
#209, Trabajador 0.58.07). Resultado: **40 de 40 iguales con y sin caché**, y
contra la lectura vieja solo cambia esa clasificación (totales, período, CUIT,
códigos, importes y veredictos idénticos). Con caché el recibo cuesta US$ 0,0178
contra US$ 0,0237 y el p95 baja de 10,2 a 7,0 s. **Caché encendido en Pruebas.**
Vuelta atrás: `EXTRACTOR_CACHE=0`, sin deploy de código.

### Estado final de Pruebas (cierre de la tanda, 2026-11-05)

Web `0.5c-512mb` × 1 con un worker, base `0.1c-256mb` (se bajó de plan al
terminar), `MOCK_EXTRACTOR=0`, `EXTRACTOR_CACHE=1`, `DB_POOL_SIZE=15`,
`DB_MAX_OVERFLOW=10`, `ENMASCARADO=activo`, modelo de recibos `claude-sonnet-5-5`.
Versiones: Trabajador 0.58.08, Admin 0.77.06, Plataforma 0.65.06. Toda la medición
de carga (ráfagas, día de cobro) se hizo con `MOCK_EXTRACTOR`: **la IA no se midió
bajo carga**, solo en exactitud, de a dos recibos a la vez.

**Qué queda**: una bitácora de cambios de Reglas (BACKLOG.md); topes de peso de
logos e imágenes, un workspace de Anthropic por entorno y el comentario viejo de
`carga/lote_bancaria.py` sobre el CUIL impreso inválido (BACKLOG.md); y el cambio
de plan en caliente, que **SDN decidió no probar** (nunca se haría en un día de
cobro en hora pico).

### Cambio de método (2026-11-05, pedido de SDN)

Code planifica y coordina; los desarrollos, el QA y el deploy se delegan a agentes
(Sonnet 5.5), varios en paralelo, con reportes cortos con ejemplos y los errores
clasificados por origen: **la app, los recibos de prueba o la configuración**. La
clasificación nació en esta tanda, donde los 11 «no esperados» resultaron ser de
configuración y no de la app, y se estuvo cerca de corregir el motor por algo que
el motor ya hacía bien. Regla vigente en
«Método de trabajo» de CLAUDE.md.

## Toda imagen se achica al subirla: topes por tipo (2026-11-05, Trabajador 0.58.09, Admin 0.77.07, Plataforma 0.65.07)

**Qué se pidió.** SDN, durante las pruebas de rendimiento de La Bancaria: «ningún
logo necesita ser tan grande». El logo de La Bancaria pesaba 996 KB y el de SMATA
1,1 MB, y con 200 lectores esos bytes viajando en cada pantalla clavaban el pool
(ya documentado en «Rendimiento con el lote de La Bancaria»; los PR #203 y #204
dejaron de leerlos si nadie los pide, esto ataca el peso en sí: ancho de banda de
servir cada imagen y tamaño de la base). El plan de una página se aprobó el
2026-11-05 con dos decisiones de SDN: **un GIF animado queda como imagen fija del
primer cuadro**, y **también se achica lo ya guardado**, con un script con ensayo y
confirmación.

**Qué se decidió (PR #216, merge 9ce5aac).** Toda imagen se achica en el servidor
al subirla (`imagenes.achicar(datos, perfil, nombre)`, puro, no importa `db`); el
servidor no confía en lo que haga el navegador (la foto de perfil ya se achicaba
allá, y sigue). Tope de entrada de 8 MB. Perfiles, por lado mayor: `logo` 512 px
(es el único que admite SVG, tal cual, hasta 200 KB), `firma` 800, `perfil` 512
(afiliado y empresa), `publicacion` 1.600 (noticias y beneficios) y `adjunto`
1.600 (imágenes de notificaciones y trámites). La salida es siempre webp, con
canal alfa si la original lo tiene (sigue valiendo «Logos sin fondo blanco
forzado»), con la orientación EXIF respetada y sin agrandar nunca: una imagen
más chica que el tope solo se recomprime. Los adjuntos PDF y Word pasan intactos.
Quedan **fuera a propósito**: el contrato, el convenio, los recibos y comprobantes
que lee la IA, las fotos de portada de los modelos (`fotos_tema`, que ya tenían su
normalización) y los Recursos de `/entornos`. Video: la app no acepta video; una
noticia con video lleva el link. Una imagen inválida da 400 o un aviso en pantalla,
nunca 500.

**Lo que encontró el QA independiente antes del merge** (dos vueltas):
- **Bomba de píxeles.** Un PNG gris de 11.000 x 11.000 pesa 117 KB, pasa el tope
  de 8 MB y al decodificarse lleva el proceso a 606 MB; Pruebas corre con 512 MB,
  así que una sola subida lo tumbaba. Ahora hay un tope de **40 millones de
  píxeles que se mira ANTES de decodificar** (`PIXELES_MAXIMOS`, leyendo solo la
  cabecera). Verificado en la segunda vuelta: el rechazo tarda 0,01 s y la
  memoria no se mueve.
- **SVG con código.** Un SVG con `<script`, manejadores `on*=` o `javascript:` se
  aceptaba y se servía tal cual (defecto previo a este bloque, en los logos): ahora
  se rechaza, igual que los que declaran entidades o DTD.
- **Falso positivo de SVG (PR #217, merge ff75f42, Plataforma 0.65.09).** En la primera
  corrida sobre lo ya guardado, el logo de La Bancaria quedó afuera: es un PNG real con
  metadatos C2PA que mencionan `<svg` en los primeros 4 KB, `imagenes._es_svg` lo tomó por
  SVG y lo rechazó («supera 200 KB»). Ahora un archivo con firma PNG, JPEG, GIF, WEBP o BMP
  nunca es SVG (con test).
- El selector de firma ofrecía SVG, que el servidor rechaza (se corrigió el
  selector).
- Siete archivos de tests viejos subían bytes falsos como si fueran una imagen y
  dejaron de servir con la regla nueva: se pasaron a imágenes reales
  (`ayuda_imagenes.imagen_real`).
- El redirect de error de Notificaciones perdía su ancla.

**La red de seguridad.** `test_imagenes.py` (18 tests) es fail-closed con `ast`:
toda ruta cuya firma tenga un `UploadFile` queda clasificada (pasa por
`imagenes.achicar` o está en la lista cerrada de excepciones, los documentos que
no son imágenes), y una ruta nueva sin clasificar hace fallar el test. Es la
misma idea que los demás tests de puertas de este proyecto.

**Lo que ya estaba guardado (PR #215, merge 70a9452, Plataforma 0.65.08, `achicar_imagenes.py`).** Recorre 15
columnas de 12 tablas (logos y firma del sindicato, los dos logos de plataforma,
la foto de afiliado y de empresa, las dos imágenes de noticias, la de beneficios,
los adjuntos de notificaciones y de trámites de los dos actores y los archivos de
respuestas de trámite) con el MISMO `imagenes.achicar` y el perfil de cada columna.
Tres modos: `diagnostico` (solo lectura, todo con `octet_length` en SQL: no trae
bytes), `aplicar` (ensayo: dice «peso antes -> después» sin escribir) y `aplicar
--si --quien X` (escribe; `--tabla` para acotar). Reglas: solo toca filas por
encima del peso objetivo de su perfil (100 KB logos y fotos de perfil, 150 KB la
firma, 400 KB publicaciones y adjuntos) y **solo escribe si el resultado pesa 90 %
o menos del original**, por eso una segunda corrida no cambia nada. Una
transacción con commit **por fila**: un Job de Render no puede sostener una
transacción abierta más de 30 s (`idle_in_transaction_session_timeout`). En
noticias y beneficios regenera la versión `_norm` desde la achicada. Lo que
`imagenes` rechaza y los SVG quedan como están y se listan al final. **Sin tabla
nueva**: la traza es el log del Job y el respaldo es el backup diario de Render
más la recuperación a un punto en el tiempo. Procedimiento en `DESPLIEGUE_RENDER.md`,
«Achicar las imágenes ya cargadas». La Demo se corre con la próxima promoción.
**Resultado en Pruebas** (Plataforma 0.65.09 desplegada; Jobs de Render
diagnóstico, ensayo, `--si --quien SDN` y diagnóstico de nuevo, todos exitosos).
Total: 13,14 MB en 75 imágenes pasaron a 5,75 MB. Había 10 imágenes sobre su
objetivo y después quedaron 0: esas 10 pasaron de 7,91 MB a 0,52 MB, sin rechazos en
la corrida final. Logo de La Bancaria (sindicato 6): 996.138 bytes a 28 KB (webp
512 x 171; lo que sirve `/logo/6` baja de 338 KB a 60 KB, porque `logos.recortado`
lo re-encoda a PNG); logo del sindicato 5: 1.100 KB a 18 KB (512 x 512); la columna
de logos de sindicatos, de 2,09 MB a 0,11 MB. Logo de Colm3na: claro 237 a 14 KB,
oscuro 161 a 15 KB. Noticias: imagen1 id 9 de 1.126 a 90 KB, id 101 de 1.100 a
40 KB, imagen2 id 2 de 1.330 a 44 KB, con la `_norm` regenerada. Adjuntos de
trámites (`respuestatramite`): 546 a 39 KB, 702 a 108 KB y 828 a 137 KB; la tabla,
de 3,50 a 1,75 MB. Sin filas sobre el objetivo desde el principio: firmas, fotos de
perfil, beneficios, notificaciones y notas de trámite. Respaldo: la base de Pruebas
no tiene exportaciones manuales, así que se corrió con la recuperación a un punto en
el tiempo (disponible desde el 2026-10-29). La Demo no se tocó: va con su próxima
promoción.

**Incidente del día, origen GitHub.** Durante unos 10 minutos todo `git push` del
repo falló con `remote: fatal error in commit_refs` mientras la API respondía bien;
se resolvió solo. Si vuelve a pasar: esperar un minuto y reintentar.

**Método.** Tres agentes en paralelo (desarrollo, QA independiente en dos vueltas e
implementación/deploy) coordinados por Code, según la regla del 2026-11-05.


## El semáforo ya generado vuelve a ofrecer ir a ARCA (2026-11-06, Trabajador 0.58.10)

Reportado por SDN en Pruebas: una vez generado el semáforo (o al volver a entrar con
el dato guardado) la tarjeta de "Mis aportes" solo dejaba "Actualizar con otra
captura", sin forma de volver a ARCA para regenerar la consulta (captcha y captura
nueva). Ahora `semRender` muestra las mismas dos acciones que la primera vez, el
enlace "1 · Consultar en ARCA" (otra pestaña) y "2 · Subir captura de ARCA", con una
línea que explica "Para actualizarlo, consultá ARCA de nuevo y subí la captura".
Las acciones salen de una sola función (`semAcciones`) que comparten `semApagado` y
`semRender`; se reusan `.sem-acciones`, `.sem-paso`, `.th-acc` y `.th-tile`, que ya
tienen estilo en laguna y noticiero, así que no hay CSS nuevo. El input
`arca-file2` desaparece (un solo `arca-file`). Test nuevo en
`test_semaforo_persistente.py`.

## El 502 del recibo de AFIP 2011: era memoria (OOM), no el código de validar (2026-11-06, Trabajador 0.58.11 y 0.59.02)

**Qué pasó.** SDN subió desde la app del celular, en Pruebas, la foto de su recibo
real de AFIP (septiembre 2011, el mismo de «CUIT OCULTO»). `POST /api/leer` anduvo
y la pantalla «Revisá lo que leímos» mostró los datos. Al confirmar, `POST
/api/validar` devolvió un **502 inmediato** y la pantalla mostró un error crudo del
navegador. Pruebas corría `main` en 58a7970 (merge del 2026-11-05 21:24 -03), la
misma noche de los merges #217 y #218, del Job de `achicar_imagenes.py` y de las
pruebas de carga con cambios de plan.

**Lo que se hizo para reproducirlo.** Se armó el JSON que `extractor.extraer()`
devolvería para ese recibo (19 líneas, totales 27.892,56 / -11.654,42 / 16.238,14,
período 2011-09, último depósito del 13/09/2011), se cargó un sindicato con los
conceptos y las fórmulas de `data/seed_aefip.json` más los aportes de ley y se
llamó a `/api/validar` con `TestClient` y la sesión del CUIL 20202790411. **Contesta
200** con JSON, el neto da 16.238,14 y el sistema avisa `tope_no_verificable`
(`data/topes_ss.csv` arranca en 2014-09: para 2011 no hay tope y se compara contra el
sueldo entero, con el aviso). Lo mismo con el recibo subido por segunda vez (los
conceptos ya cargados como pendientes), con los conceptos vinculados a los genéricos
y con 24 variantes de lo que una IA puede devolver: importes como texto argentino,
con `$` y miles, `null`, «NaN», `1e999`, cantidades como texto, códigos numéricos,
líneas sin código ni descripción, período en letras / `09/2011` / `2011-9` /
`2011-13` / nulo, depósito con barras, nulo o en texto, totales en texto o nulos,
empleador o empleado nulos, CUIT numérico. Ninguna da 5xx. Tampoco encontré en el
camino nada que mate un proceso: sin recursión, `NaN` e infinitos pasan por
`a_numero` y no llegan al JSONB, y `error_no_manejado` / `_capturar_en_sentry` /
`telegram.avisar_error` no lanzan ni bloquean. Un error de Python en esa ruta
habría sido un **500 con JSON y código** (E-RECIBO-03), no un 502.

**Causa: confirmada después con el log y los eventos de Render, y no estaba en
`/api/validar`.** Un 502 no es una excepción de la app; esta vez la hipótesis que
había quedado anotada (falta de memoria en la lectura de la foto) fue la buena, y la
de los deploys y reinicios por variables, la de la vez anterior, no. Los datos
(Pruebas, 2026-11-06, UTC): a las 19:04:26 un `POST /api/leer` desde un Android (la
foto del recibo de AFIP sacada con el celular) devolvió **502 a los 4.040 ms**; a las
19:04:30 el evento `server_failed` dice `oomKilled` con `memoryLimit: 512Mi`; a las
19:04:31 la instancia se reinició y recién a las 19:04:44 volvió a contestar (todo lo
demás, hasta las 19:05:30, dio 502 en 1 a 7 ms: la app no estaba). **No hubo deploy ni
cambio de variables** (el último fue horas antes). El 502 no fue en `/api/validar`
como se contó al principio: ahí nunca se llegó en ese intento. La métrica de memoria
mostraba la instancia **plana en 353-357 MiB** desde las 18:50 (205 MiB tras reiniciar,
219 a los cinco minutos): el margen hasta los 512 MiB era de ~155 MiB y la lectura de
una foto de celular lo pasó en cuatro segundos.

**Lo que sí era un defecto, y se corrigió: la pantalla.** Los fetch del flujo del
recibo hacían `if (!r.ok) { const e = await r.json(); ... }`. Un 502/503/504 de
Render trae HTML o texto, así que `r.json()` reventaba con «Unexpected token '<'» y
la persona veía eso. Ahora `/api/leer`, `/api/validar`, `/api/aportes`,
`/api/reportar`, `/api/enviar-sindicato` y `/api/mis-recibos` pasan por
`pedirJson()` (`templates/trabajador.html`): una red caída, una respuesta que no es
JSON (aun siendo 200) o un 5xx sin cuerpo de la app muestran «El servidor no
respondió. Probá de nuevo en un minuto.» con el código de estado en chiquito
(«Código HTTP 502»); un JSON de la app (E-...) se muestra como siempre; un 422 con
`detail` en lista ya no pinta «[object Object]»; y un error propio de la pantalla
(un defecto de JS) queda en la consola con un mensaje de la app, no el del
navegador. Con un error transitorio el panel suma un botón **Reintentar** que
repite el mismo paso sin perder lo que ya se leyó (el «Volver a intentar» recarga y
empieza de cero). Probado en el navegador con respuestas simuladas (502 HTML, 503,
504 vacío, 200 HTML, 500 y 503 JSON, 422, 404, red caída) y sobre la página real de
`/app`.

**Test.** `test_recibo_afip_2011.py`: el recibo de punta a punta, repetido, las
variantes, un payload roto (JSON siempre) y una puerta estática que falla si un
fetch del flujo vuelve a leer JSON a ciegas.

## Las fotos de portada las sube el sindicato en Apariencia (2026-11-06, Admin 0.78.01, Plataforma 0.65.10)

**Pedido de SDN:** «La funcionalidad de subir fotos debiera quedar
definitivamente en el admin del sindicato, sin la necesidad de que antes haya
sido subida en plataforma. Dejemos un alta de imágenes (formato, colores, etc.)
consistente en un solo lugar.» El dolor de fondo: la portada de La Bancaria
«no se veía» (HISTORIAL, 2026-10-24) porque la biblioteca de Pruebas no tenía
ninguna foto disponible para ese sindicato, y solo plataforma podía cargarla.

**Qué cambió.**
- `FotoTema.sindicato_id` (nullable, FK a `sindicato`, índice; migración
  `a9c2e4f6b8d1`). NULL = biblioteca global de plataforma (todo lo existente,
  sin cambio de comportamiento); con valor = foto propia de ese sindicato.
  Una propia se guarda `publicada=True`, `todos_los_sindicatos=False`,
  `sindicatos=[sindicato_id]` (coherente, pero no se edita: no hay borrador ni
  alcance). Borrar un sindicato borra sus fotos propias.
- `db.py`: `crear/editar/borrar/reemplazar_archivo_foto_tema` y `fotos_de_tema`
  reciben el ámbito (`sindicato_id`; None = global). `_foto_del_ambito` hace que
  una foto de otro ámbito sea como si no existiera: ni plataforma toca las
  propias por su ruta, ni un sindicato toca las ajenas ni las globales (404).
  `fotos_disponibles` = propias (más nuevas arriba) + globales publicadas para él.
- Rutas nuevas, todas `SECCION_SUPER_ADMIN` y con `_exigir_super_admin`:
  `GET/POST /admin/apariencia/fotos`, `POST .../fotos/{id}`, `.../{id}/archivo`,
  `.../{id}/borrar`. Mismo contrato JSON que `/plataforma/fotos-tema`; el
  sindicato sale SIEMPRE de la sesión. Ambas puertas con archivo normalizan con
  `main._normalizar_foto_subida` (`fotos_tema.normalizar`) y quedaron como
  excepciones declaradas en `test_imagenes.py`.
- Pantalla: tarjeta «Tus fotos de portada» en Apariencia, fuera del formulario
  de arriba (no se anidan formularios y sus campos no cuentan como «cambios sin
  guardar»), con `static/fotos_propias.js`. El selector marca cada foto «Tuya» o
  «De Colm3na». Tras cada cambio la página se recarga para que el selector (que
  dibuja el servidor) lo vea y se reabre la misma foto; si el formulario de
  arriba está sin guardar, no se recarga y se avisa.
- **Un solo lugar para las reglas**: `fotos_tema.reglas()` (formato, 8 MB,
  600 px, lado largo 1.600, niveles de color), global de Jinja `fotos_reglas`.
  Los textos de ayuda de `/plataforma` y de Apariencia y los topes del JS de
  las dos pantallas se leen de ahí. Los mensajes de `normalizar` también.
- `fotos_tema.normalizar` ahora mira los píxeles antes de decodificar (tope de
  `imagenes.PIXELES_MAXIMOS`): la ruta pasó a usarla cada Super Admin y no solo
  plataforma.
- La pestaña Fotos de `/plataforma` queda para la biblioteca global opcional y
  su ayuda dice que cada sindicato sube las suyas desde Apariencia.

**Decisión a confirmar por SDN:** `/foto-tema/{id}` y `/color` sirven una foto
propia a cualquiera que tenga el id (como el logo y las globales publicadas);
el aislamiento está en listar, editar, borrar y elegir. Los ids son
consecutivos, así que alguien podría enumerarlas. Si se prefiere, se exige
sesión del sindicato dueño (o del trabajador/empresa de ese sindicato) en esas
dos rutas, a costa de que la portada pública (antes del login) no las muestre.

**Tests:** `test_fotos_admin.py` (nuevo) más los existentes de fotos,
Apariencia, imágenes, rutas de áreas, mapa funcional y migraciones. Verificado
además con un robot de navegador (Chromium, descartado) sobre la pantalla:
subida inválida y chica con aviso, subida buena, foco, descripción, aparición
en el selector, cambio de modelo y borrado.

## Alta de administradores y clave inicial (2026-11-06, Admin 0.79.01, Plataforma 0.65.11)

**El pedido de SDN**: «tenemos que clarificar dónde se dan de alta los
administradores y cómo ingresa la clave, porque quedó en plataforma el alta y
ponerle una clave inicial».

**Qué había**: el primer Super Admin lo da de alta plataforma
(`POST /plataforma/usuario`, con una `clave_inicial` escrita a mano) y los
demás el Super Admin del sindicato (`POST /admin/usuario`, también con
`clave_inicial`). Las dos pantallas decían «la persona la cambia en su primer
ingreso», pero **nada lo exigía**: `debe_cambiar_clave` se escribía en True y
nadie lo leía, la persona no podía cambiar su clave (solo plataforma) y el
Super Admin tampoco podía restablecer la de su gente. La clave transitoria era
en los hechos la definitiva. Los usuarios de plataforma sí tenían el flujo
completo (`plataforma_completar.html`).

**Qué se hizo**
- **Documentación**: sección «Alta de administradores y clave inicial» en
  `CLAUDE.md` (tabla de quién da de alta a quién y dónde, cómo nace la clave,
  primer ingreso, cambio y restablecimiento), punto 36 cerrado, README.
- **Primer ingreso obligatorio**: `POST /admin/login` valida la clave contra
  `CuentaPanel`; si `debe_cambiar_clave`, NO abre la sesión y manda a
  `/admin/cambiar-clave?token=` (`auth.firmar_paso`, propósito
  `cambio_clave_panel`, 10 minutos). El POST vuelve a verificar la transitoria
  (el token solo no alcanza), exige 8 caracteres (`CLAVE_MINIMA_PANEL`; el
  afiliado sigue en 6) y distinta de la transitoria, cuenta los fallos en el
  freno del login, fija la clave nueva con `db.fijar_clave_panel(..., False)` y
  recién entonces abre la sesión o el selector de sindicato
  (`_seguir_al_panel`, compartido con el login). Pantalla
  `admin_cambiar_clave.html` sobre `_clave_base.html` (la misma del afiliado).
- **Dónde vive la bandera**: en `CuentaPanel.debe_cambiar_clave` (ya existía,
  **sin migración**). `UsuarioSindicato.debe_cambiar_clave` queda como puerta
  de entrada de un alta (lo copia `_mover_clave_a_la_cuenta`).
- **Cambiar mi clave**: «Tu cuenta» de la portada → `POST /admin/cuenta/clave`
  (JSON). Pide la actual, 8 caracteres, distinta; vale para todos los
  sindicatos de la persona. Ruta exenta de sección (`RUTAS_ADMIN_SIN_PERMISO`,
  junto con `/admin/cambiar-clave`). Estilos en las hojas de los dos modelos.
- **Restablecer clave** (`POST /admin/usuario/restablecer-clave`, sección
  `SECCION_SUPER_ADMIN` + `_exigir_super_admin`): clave al azar de 8 (el mismo
  alfabeto y la misma pantalla de una sola vista que el restablecimiento del
  afiliado), transitoria. Rechaza: usuario de otro sindicato o dado de baja
  (como inexistente), a uno mismo (`clavepropia`), a quien tiene fila en OTRO
  sindicato aunque esté de baja (`clavecompartida`: la clave es una sola y
  abre el otro panel) y a quien no tiene clave (`sinclave`).
- **Plataforma**: `POST /plataforma/reset-clave` (tipo sindicato) ahora deja la
  clave como transitoria (antes `debe_cambiar=False`: quien la recibía la
  conservaba tal cual), y los textos del alta del primer admin y de la tarjeta
  de reset lo dicen.
- Mapa funcional: «Clave del operador (primer ingreso y cambio)».
- Tests nuevos: `test_admin_clave_inicial.py`; ajustados `test_cuenta_panel.py`,
  `test_areas_rutas.py` y `test_alcance_seccional_panel.py` (más las semillas
  de otros tests, que ahora declaran `debe_cambiar_clave=False`).

**Para el despliegue**: la bandera estaba en True desde el alta y nadie la
leía, así que toda cuenta del panel que nunca pasó por un reseteo de
plataforma hubiera tenido que elegir clave en su próximo ingreso, sin aviso
(Pruebas y Demo incluidas). Al integrar la rama (2026-11-06) se sumó la
migración de datos `b2d4f6a8c0e2`, que pone la bandera en False en todas las
cuentas existentes: la obligación corre solo para las altas y los reseteos
hechos desde esta versión.

**Decisiones abiertas para SDN**: (1) la transitoria del panel no vence (la de
plataforma vence a los 7 días); (2) lo que escribe quien da el alta no tiene
largo mínimo (las semillas de los tests usan «x»); (3) la clave transitoria no
se manda por mail a propósito.

### El pico de memoria de la lectura de una foto: de ~150 a ~40 MiB (Trabajador 0.59.02)

**Qué pasaba.** Una foto de celular de 12 MP (4000x3000) son 36 MB por copia ya
decodificada, y el camino de `/api/leer` hacía varias: `lectores.abrir_imagen`
decodificaba, transponía por el EXIF y convertía a RGB (tres copias vivas, la última
sin necesidad); `leer_foto` la achicaba a 2.000 px para el OCR; `enmascarado.tapar`
hacía `convert("RGB").copy()` (dos copias de la imagen entera); `_codificar` la
achicaba otra vez a 3.000 px; el diagnóstico de Pruebas
(`ENMASCARADO_GUARDAR_IMAGENES`) decodificaba la enviada de nuevo; y la página
quedaba en `prep.pagina` viva durante TODA la llamada a la IA, que dura segundos.
Un PDF no estaba mejor: `pdf2image` dibujaba **todas** las páginas a 150 dpi y
se quedaba con la primera.

**Medido** (foto sintética de 12 MP con ruido, texto y EXIF 6; un Tesseract
simulado que copia la imagen como `SetImage`; pico del working set sobre la línea de
base de ~72 MiB, muestreado cada milisegundo en un proceso aparte):

| etapa | antes | después |
|---|---|---|
| `preparar` (decodificar + EXIF + OCR + tapar + base64) | 151 MiB | 25 MiB |
| diagnóstico (dos JPEG a 1.600 px) | 122 MiB (se sumaba a los 49 que seguían vivos) | 41 MiB |
| payload a la API | 3 MiB | 3 MiB |
| memoria que queda viva durante la llamada a la IA | 49 MiB | 3 MiB |
| imagen que viaja (base64) | 2,3 MB (3.000 px) | 1,2 MB (2.000 px) |

**Qué se hizo.** (1) **Se decodifica una sola vez y ya reducida**
(`lectores.abrir_imagen`): la cabecera dice el tamaño, un JPEG se abre con `draft`
(libjpeg lo decodifica a 1/2, 1/4 o 1/8 sin pasar por el tamaño completo: la foto
de 12 MP se abre directamente en 2.000x1.500, 9 MB), la rotación del EXIF se hace en
el lugar sobre la imagen chica y no se hace `convert` si ya es RGB. (2) **Un solo
lado para todo**: `imagenes.LADO_MAXIMO_LECTURA = 2000`; OCR, tapado y lo que viaja
usan la MISMA imagen, así que las cajas del OCR (factor 1, ya no escalan) caen sobre
lo que se tapa. La IA achica sola lo que pasa de ~1.568 px, así que 2.000 no le
quita lectura; y es el lado que el OCR ya usaba. (3) `tapar` hace una copia, no dos;
`_codificar` y `_jpeg` no copian de más; el diagnóstico usa la página ya reducida
en vez de abrir otra vez los bytes subidos; `_preparar_para_ia` suelta la página
apenas termina el diagnóstico. (4) Una página de PDF se dibuja a 150 dpi con tope de
lado (`lectores._escala_de`; un A4 sigue dando 1.240x1.754), y la ruta de
`pdf2image` del extractor lee solo la primera página y con el mismo tope. (5) **Tope de
entrada**, mirado en la cabecera antes de decodificar: más de 40 millones de píxeles
para un JPEG (se abre reducido) o de 16 millones para cualquier otro formato (se
decodifica entero) da **400 con `E-IMAGEN-01`** en `/api/leer` y `/api/aportes`
(y en el aprendizaje y la calculadora, que pasan por `_preparar_para_ia`), con el
enmascarado prendido o apagado, sin decodificar nada.

**El test** (`test_memoria_lectura.py`) mide el pico con la foto de 12 MP en un
proceso aparte y exige menos de **80 MiB**: con el cambio da ~42 y sin él ~151, así
que cae con holgura si vuelve el camino de tres copias. Es la mitad del margen que
tenía Pruebas (155 MiB) para lo que pasa por delante de Tesseract. También fija
que la foto sale derecha (1.500x2.000 desde 4.000x3.000 con EXIF 6), que las cajas
caen dentro de la imagen tapada, los 400 y la escala del PDF.

**Lo que no se pudo medir.** Tesseract no está en la PC con Windows: el doble copia
la imagen como `SetImage`, pero la memoria propia de Tesseract (la imagen de
Leptonica y el reconocimiento LSTM de una página de 2.000 px) se estima en decenas de
MiB y es la misma antes y después, porque el OCR ya leía a 2.000 px. Con el pico
propio en ~40 MiB queda margen, pero no 155 menos nada: Tesseract va encima. Los
lectores simultáneos no se limitan (el cupo de `ENMASCARADO_CUPO` es solo del OCR,
la decodificación de dos fotos a la vez se suma).

**Por qué la base en reposo era 356 MiB y no 205** (diagnóstico, sin cambios).
Importar `main` solo cuesta ~135 MiB (FastAPI, SQLModel, el cliente de Anthropic,
numpy, pypdf, pywebpush, sentry; medido en Windows). En Linux, con uvicorn, el OCR
precargado, los hilos y el pool de la base, eso es el 205 que se vio al reiniciar. Los
~150 MiB que se suman en horas no tienen un dueño medido en Render, pero hay
candidatos, en este orden de probabilidad: (a) **el mapa funcional** (`/entornos/mapa`)
se arma una vez por proceso y queda en memoria: medido, **+46 MiB** retenidos tras
armarlo; (b) las 51 plantillas Jinja compiladas, que se cachean en el proceso:
+13 MiB; (c) la fragmentación de glibc con el threadpool de FastAPI (una arena de
`malloc` por hilo): las pruebas de carga y los lotes de la noche del 5 de
noviembre dejan el heap grande aunque el uso baje, y es lo que más suele inflar un
Python en Linux; (d) las conexiones del pool y los cachés chicos (`logos._cache`, hasta
64 logos recortados). El modelo de embeddings del convenio (2,1 GB) queda descartado:
no cabría en 512 MiB, así que en Pruebas el RAG no se usa. **Recomendación para SDN**
(la decide él): que el servicio de Pruebas no corra a menos de 1 GB mientras se prueben
fotos reales (el plan de 512 MiB deja 155 MiB de margen, y un pico de lectura se come la
mitad); poner `MALLOC_ARENA_MAX=2` en Render (cambia el reinicio y se mide: debería
bajar el reposo sin tocar código); y, si se quiere seguir en 512 MiB, soltar el mapa
funcional de la memoria después de servirlo (hoy no se vuelve a pedir solo). Para
confirmarlo sin adivinar: reiniciar, mirar la memoria a los cinco minutos, abrir
`/entornos/mapa` y volver a mirar.

### Memoria en reposo y por lectura, segunda vuelta (Trabajador 0.59.03, Plataforma 0.65.12)

Pedido de SDN después del OOM: dejarlo lo más estable posible y ver si las copias de la
imagen se pueden reducir todavía. Todo medido con el mismo método que la tanda anterior
(working set muestreado cada milisegundo, foto sintética de 12 MP con EXIF 6, Tesseract
simulado). En el mismo momento se puso `MALLOC_ARENA_MAX=2` en Pruebas por la API de
Render (medirlo es de SDN, después del reinicio).

**1. El mapa funcional ya no se queda con el grafo.** Armarlo lee ~100 archivos con
`ast` (main.py son 11.700 líneas); el pico se libera en Python pero el proceso no lo
devuelve al sistema, y lo que quedaba era memoria retenida por una pantalla que casi nadie
abre. `mapa_funcional.armar_aparte()` lo arma en un **proceso hijo** y le devuelve al
servidor dos líneas de texto (el resumen y los datos en JSON); el servidor arma el HTML y
guarda solo `html_z`, el HTML **comprimido con zlib**, y el resumen. Si el hijo no puede
arrancar, se arma en el servidor como antes. «Actualizar desde el código» rehace lo mismo.

| | antes | después |
|---|---|---|
| memoria retenida al armarlo la primera vez | +51,1 MiB | **+3,4 MiB** |
| al apretar «Actualizar» | +14,8 MiB más | **+0,0 MiB** |
| lo que queda guardado | 233 KB de HTML más el grafo | 38 KB comprimidos |

**2. Qué queda de las copias de la foto** (pico por lectura, con el diagnóstico de
Pruebas prendido, que es el caso pesado): **de 41,7 a 29,4 MiB**, y lo que sigue
vivo después de `preparar` mientras la IA contesta, **de 13,0 a 2,1 MiB**. Cuatro
cambios chicos: (a) `enmascarado.tapar(..., en_lugar=True)` dibuja los tapones sobre la
misma imagen en vez de copiarla (la original no se usa más: 9 MB menos); (b) el
diagnóstico de Pruebas se arma **adentro de `preparar`**, mientras la imagen está en
memoria, y viaja como dos JPEG de ~0,5 MB (`Preparado.diagnostico`): ya no se devuelve la
página PIL (`Preparado.pagina` desapareció), no se vuelve a decodificar la enviada desde su
base64 ni se reabren los bytes subidos; (c) `_preparar_para_ia` no necesita soltar nada
porque nada queda colgado; (d) `getbuffer()` en vez de `getvalue()` al codificar. Lo
que queda es el piso: la imagen reducida (9 MB), la rotación del EXIF que la duplica un
instante, y la copia que hace Tesseract en `SetImage`. Bajar de ahí obligaría a rotar sin
copiar (no se puede) o a leer a menos de 2.000 px (perdería lectura del OCR), así que no
se toca. El base64 que viaja a la IA (1,2 MB) y el JPEG que lo origina no valen el cambio.

**3. Cupo de lecturas simultáneas** (`LECTURA_CUPO`, default **2**; `LECTURA_ESPERA_S`,
default 45). Con ~30 MiB de pico por documento, dos a la vez son ~60 MiB; cinco, los 155
MiB de margen de Pruebas. Es un `asyncio.Semaphore` alrededor de `preparacion.preparar`
en `_preparar_para_ia`, que comparten `/api/leer`, `/api/aportes`, el aprendizaje del admin
y la calculadora: esperar no ocupa ningún hilo del threadpool (con un `threading.Semaphore`,
cuarenta fotos en cola se hubieran llevado los hilos que necesitan las demás pantallas).
Con el cupo lleno **el pedido espera su turno y se lee**; solo si espera más de 45 s
contesta **503 `E-SERVIDOR-04`** («Estamos leyendo muchos documentos a la vez…»), y la
pantalla del afiliado ya lo trata como transitorio y ofrece Reintentar. No se limita la
llamada a la IA: lo que queda vivo mientras contesta son 2 MiB. Por qué 2 y no 1: la espera
del OCR ya es de uno a la vez (`ENMASCARADO_CUPO`), así que lo que se superpone entre dos
fotos es la decodificación y el tapado, que son CPU corta; con 1 una foto lenta le sumaría
su OCR a la siguiente, y con 3 el peor caso (90 MiB) ya se come más de la mitad del margen.

**4. Otros candidatos de la base en reposo.** El caché de logos (`logos._cache`, hasta 64
entradas) **ya guardaba bytes codificados**, no imágenes PIL: no hay nada que cambiar. Las 51
plantillas Jinja compiladas suman 13 MiB y se dejan (se compilan una vez y evitan CPU en cada
pantalla). `empaquetar._cache_urls` / `_cache_paquetes` (64 entradas de fuentes, solo se
llena al exportar un paquete) y los diccionarios de intentos por IP son kilobytes. El hilo
del colector de métricas y el planificador no retienen datos. Lo que sigue sin dueño
medido son los ~150 MiB que se suman en horas en Render: con el mapa fuera de la cuenta,
el candidato que queda es la fragmentación de glibc con el threadpool, que es justamente lo
que ataca `MALLOC_ARENA_MAX=2`.

**Tests.** `test_memoria_lectura.py` (15): el pico queda bajo **55 MiB** (antes 80; mide
29 hoy, 42 con la 0.59.02 y 151 con la 0.59.01, así que falla si vuelve cualquiera de las
dos), `preparar` no devuelve imágenes y arma el diagnóstico dentro, `tapar` en el lugar, y el
cupo (nunca más de 2 a la vez, nadie se rechaza, 503 con su código si la espera pasa el
tope, mismo cupo para leer y aportes). `test_mapa_funcional.py` (+2): lo que queda en
memoria es texto comprimido, y si el hijo falla se arma en el servidor.

## Tu día: artículos con fuente y la trivia diaria de diez preguntas (2026-11-10, Trabajador 0.60.01, Admin 0.80.03)

Pedido de SDN: lo que abre la franja «Tu día» era «una ventana con un contenido
mínimo» (un párrafo); los artículos de interés tienen que tener título, tres o
cuatro párrafos con lo interesante y un enlace al origen, en TODOS los rubros;
y Entretenimiento pasa a ser una trivia más divertida: diez preguntas, puntaje
de 1 a 10, comentarios elogiosos crecientes a partir de 5 y un mensaje de
ánimo por debajo, con un kit de preguntas por día que se renueva solo a la
madrugada o con el primero que entra. (SDN escribió «comentarios religiosos»;
se tomó como «elogiosos», que es lo que cierra con el resto del pedido.)

**El artículo.** Cada ítem de `data/tu_dia/*.json` lleva ahora `parrafos`
(lista de 3 o 4) y `url` (https, a la institución que nombra `fuente`), además
de lo que ya tenía; `texto` queda como resumen. `tu_dia.parrafos_de` devuelve
los párrafos o, si un ítem no los tuviera, su `texto` como único párrafo (la
hoja nunca queda vacía); `url_de` solo deja pasar `https://` (lo que viaja se
dibuja como enlace). La hoja (`static/tu_dia.js`, `llenarHoja`) pinta los
párrafos con `textContent` y la fuente como enlace que se abre aparte
(`rel=noopener`), con el ícono `ic-externo` sumado al sprite de la portada. El
dólar y el clima también llevan su enlace (`tu_dia.URL_BCRA`,
`tu_dia_fuentes.URL_CLIMA`). **El contenido lo escribieron 12 agentes en
paralelo** (10 para las 497 efemérides, 2 para los otros cuatro rubros) con
las instrucciones de `INSTRUCCIONES_PARRAFOS.md` (redacción propia, sin
contradecir lo que ya decía el ítem, sin opinión política, sin inventar lo que
no se sabe), fusionados por un script que exigió 3 o 4 párrafos y url https en
cada uno. Sigue todo `revisado: false`: las urls son en su mayoría portadas
institucionales (los agentes no abrieron ninguna) y hay datos para confirmar
que los propios agentes señalaron: el INADI ya no existe (ef-0725-1 apunta a
Derechos Humanos), el Día del Libro de 1908 (ef-0615-2), siembra directa en
ef-0707-1, Ley 22.250 y Dto 911/96 en ef-0722-2, y dominios que no recordaban
con certeza (academiaportenadellunfardo.org.ar, plazahuincul.gob.ar,
dna.gov.ar, na-sa.com.ar, oac.unc.edu.ar, sanmartiniano.gob.ar,
manuelbelgrano.gob.ar, museofangio.com, cah.org.ar).

**La trivia.** `data/tu_dia/juego.json` pasó de 30 preguntas a un **banco de
210** (4 agentes: historia argentina y trabajo, geografía y naturaleza,
cultura y deporte, ciencia y vida cotidiana; 45 cada uno más las 30 de antes
con url, tema y nivel), cada una con `titulo`, 3 `opciones`, `correcta`,
`explicacion`, `fuente`, `url`, `tema` y `nivel` (facil / media / dificil).
`tu_dia.trivia_del_dia(items, hoy)` elige las diez de hoy: el banco se baraja
de forma determinista por TANDA (una tanda dura `len(banco) // 10` días, hoy
21) y cada día toma su tajada, así en una tanda ninguna pregunta se repite y
todos ven el mismo kit el mismo día; dentro del kit van de fácil a difícil.
**Cómo «se renueva sola»**: depende solo de `fechas.hoy()` (Buenos Aires), así
que a la medianoche el primer pedido ya trae el kit nuevo; no hay tarea
programada, ni fila en la base, ni nada que falle si el web estaba reiniciando
a esa hora. `comentario_puntaje(n)` da título y texto para cada puntaje
(`COMENTARIOS_PUNTAJE`, 11 entradas: aliento con «mañana» hasta 4, elogio
creciente desde «¡Aprobado!» hasta «¡Diez de diez! Impecable»), y
`item_trivia` manda el kit entero con los 11 comentarios para que el navegador
no invente textos. En la hoja: pregunta de a una con «Pregunta N de 10», diez
puntos que se van pintando (verde / rojo, colores de estado fijos), chip del
nivel, las tres opciones, la explicación con su fuente al responder y
«Siguiente»; al final el puntaje grande que corre hasta su número, el
comentario, «mañana hay diez nuevas» y «Repasar las 10 preguntas» (cada una
plegada con lo que respondiste, la correcta, la explicación y la fuente). El
avance se guarda en `localStorage` **por día y por kit** (`tudia_trivia`:
fecha + ids): una recarga retoma donde estaba, terminada se vuelve a ver el
resultado, y mañana arranca de cero; la línea de la franja dice «vas por la
pregunta 4 de 10» o «sacaste 7 de 10. Tocá para repasar». Verificado con
Playwright en Laguna y Noticiero, escritorio y teléfono, sin errores de
consola. El `RUBROS["juego"].desc` que ve el panel en Apariencia cambió
(«La trivia del día: diez preguntas con puntaje, un kit nuevo cada
madrugada»), por eso sube Admin.

**Tests** (`test_tu_dia.py`, 29): el artículo (párrafos, `texto` de respaldo,
url que no es https no viaja, el dólar con párrafos y enlace), la trivia
(diez por día, determinista, sin repetir en la tanda, de fácil a difícil, lo
dudoso y lo que no tiene tres opciones afuera), los comentarios (11 distintos,
ánimo hasta 4, elogio desde 5, escalado para otro total), la ruta con el kit
entero, y el contenido curado: todo ítem con url https, 3 o 4 párrafos de 20
palabras o más sin saltos de línea, el banco con título que termina en «?»,
explicación de 30 caracteres o más y nivel del catálogo, sin preguntas
repetidas y con banco para 20 tandas o más.

**Segunda vuelta, misma tarde (Trabajador 0.60.02).** SDN vio la franja y
pidió dos cosas: más lugar para el tema, sin ocupar más pantalla (la línea se
cortaba muy corta), y que la flecha de la derecha pase al siguiente ítem,
dejando que para entrar haya que tocar el tema. Lo primero se resolvió sin
mover el alto: la franja de escritorio toma el ancho que sobra en la fila del
saludo (`flex: 1 1 600px; max-width: 860px` en las dos hojas de modelo, antes
`flex: 0 1`) y el texto puede ir en dos líneas dentro de los mismos 44 px
(`-webkit-line-clamp: 2` en `.pt-dia-texto`, que antes era una línea con
elipsis). Lo segundo son dos botones: `.pt-dia-linea` (chip + texto) abre la
hoja y `.pt-dia-sig` (la flecha, «Siguiente», solo si hay más de un ítem)
hace `i++` y vuelve a arrancar el reloj de la rotación. Verificado con
Playwright en Laguna y Noticiero, escritorio y teléfono.

**Tercera vuelta, el reloj (Trabajador 0.61.01).** SDN: «para darle un poco
más de emoción, cada pregunta tiene 30 segundos y lo mostrás en un reloj
segundero que va consumiéndose». Los segundos los manda el servidor con el kit
(`tu_dia.TRIVIA_SEGUNDOS`, `item_trivia(...)["segundos"]`), y la hoja dibuja
en la cabecera de cada pregunta un aro SVG que se consume (`stroke-dashoffset`
sobre la circunferencia) con el número de segundos adentro; en los últimos
cinco se pone rojo (color de estado, fijo) y el número late (sin latido con
«reducir movimiento»). Se acaba = la pregunta queda como **no respondida**
(`null` en `respuestas`, cuenta como error, muestra la correcta y «Se acabó el
tiempo» con la explicación); al responder el aro se para y se atenúa. El inicio
de la pregunta se guarda junto con el avance (`g.inicio`), así una recarga a
mitad de la pregunta sigue desde donde iba y no regala 30 segundos nuevos;
cerrar la hoja a mitad de una pregunta para el reloj y la pregunta vuelve a
arrancar de cero al reabrir. Verificado con Playwright: 29 al segundo, rojo a
los 2, vencida con `[null]`, la siguiente arranca en 30 con las tres opciones
activas.

**Cuarta vuelta, el clima (Trabajador 0.61.02).** SDN vio las capturas sin
el clima y pidió no sacarlo, achicarlo si hacía falta. No se había sacado: el
afiliado de prueba de la sesión no tenía localidad ni seccional con
coordenadas, y sin eso el servidor no pide el clima. Verificado con el clima
puesto (domicilio con coordenadas + respuesta de MET sembrada en
`CacheExterna`): en escritorio entra todo; en el teléfono, con el clima a la
vista, dos líneas no alcanzaban para una línea de 55 caracteres. Se achicó el
bloque del clima del teléfono (ícono 24 → 21 px, temperatura 20 → 17 px en
Laguna y 22 → 19 en Noticiero, menos aire) y **el chip pasa arriba del texto**
(`.pt-dia-cuerpo` en columna por debajo de 900 px), así las dos líneas usan
todo el ancho que deja el clima; la línea de la trivia dejó de repetir
«Trivia:» (ya lo dice el chip). Capturas en los dos modelos.

**Quinta vuelta, la hora y la hoja del clima (Trabajador 0.62.01).** SDN:
«sacaste la hora, debajo del clima podés poner la hora» y «cuando se abra el
detalle, un pronóstico con íconos más completo». La hora no se había sacado
(en escritorio iba a la izquierda del clima; en el teléfono nunca estuvo, por
la decisión original de que el teléfono ya la muestra). Ahora **la hora va
debajo del clima en los dos anchos**: el botón del clima es una columna
(`.pt-dia-clima-fila` con ícono, temperatura y, en escritorio, el pronóstico;
`.pt-dia-hora` debajo, con la fecha al lado solo en escritorio), y sin clima
la hora queda sola como primer bloque. El bloque grande de la hora de
escritorio (22 px) desapareció: eso también le deja más ancho al tema.
**La hoja del clima** pasó de tres renglones de texto a un pronóstico de
verdad, armado con los mismos íconos del sprite: «ahora» (ícono grande,
temperatura, estado, viento en km/h, humedad y la mínima/máxima de hoy),
«las próximas horas» (una tira de hasta ocho tarjetas cada dos horas, con
desplazamiento horizontal en el teléfono) y «los próximos días» (hoy más
cinco, con ícono, estado, mínima y máxima). Lo arma el servidor:
`tu_dia_fuentes.resumir_met` devuelve además `horas`, `dias`, `viento` y
`humedad` (el tramo horario de MET dura unas 48 h y después viene cada 6 h:
las horas se cortan donde se acaba `next_1_hours`; el ícono del día es el de
las seis horas desde el mediodía, como antes). La franja sigue usando
`pronostico` (mañana y pasado). Verificado con Playwright con un MET sembrado
de 68 puntos en `CacheExterna`, Laguna y Noticiero, escritorio y teléfono.

## Fiesta SUPARA: entradas de un evento masivo con MercadoPago (2026-11-12, Plataforma 0.67.01)

**El pedido.** SDN tiene a la vista un trabajo chico para un sindicato
(SUPARA): los afiliados reservan entradas para la fiesta de fin de año, pagan
por MercadoPago a la cuenta del gremio y reciben una entrada con QR que se
escanea en la puerta. No es parte de Colm3na, es una manera de entrar al
sindicato resolviéndole rápido y gratis algo que no sabe resolver. La única
pieza que nunca habíamos hecho era el pago. Plan completo en `PLAN_FIESTA.md`;
guía para operar en `docs/FIESTA.md`.

**Qué se decidió antes de escribir** (cuatro preguntas a SDN): el afiliado
entra con legajo + DNI contra el padrón que carga el sindicato (sin clave, sin
mail); Checkout Pro por redirección con la aplicación de MercadoPago del
sindicato en variables de entorno, y un modo simulado (`MP_MOCK=1`) para
construir sin las claves; el vencimiento de una reserva sin pagar lo elige el
sindicato (30 min por defecto); el personal entra con usuario y clave propios
del evento, con un rol `puerta` que solo escanea.

**Cómo se hizo.** Tres desarrolladores en paralelo sobre un contrato escrito
(rutas, campos y contexto de cada plantilla fijados en el plan): backend
(`fiesta.py` puro, `mercadopago.py` sin SDK con `urllib` como `correo.py`,
seis modelos `Fiesta*`, migración `d7a1c3e5f9b2`, rutas en main.py), app del
afiliado con el ticket, y app del sindicato con el escáner. Los dos frontends
probaron contra stubs y después contra uvicorn real; las cuatro diferencias
de contrato que encontraron (valores del simulado, `init_point`,
`solo_verificar` en el escáner, 401 contra 403) se alinearon antes de cerrar.
Después dos QA: suite y revisión adversaria del código, y robot Playwright de
punta a punta (`e2e/test_robot_fiesta.py`).

**Lo que importa del diseño técnico.**
- Cupo general y tope por afiliado se cuentan y descuentan en la MISMA
  transacción, con `SELECT ... FOR UPDATE` sobre el evento: dos personas por
  las últimas entradas no pueden superarlo. El tope por afiliado es acumulado
  (vencidas y anuladas no cuentan).
- El vencimiento es perezoso: antes de contar o listar se pasan a `vencida`
  las pendientes con `vence < ahora` y el cupo vuelve. No hay tarea programada.
- El pago se confirma SOLO por el webhook. `x-signature` se valida con el
  manifest `id:...;request-id:...;ts:...;` y HMAC-SHA256 contra
  `MP_WEBHOOK_SECRET`, en tiempo constante; sin secreto o con firma mala, 401.
  Después `GET /v1/payments/{id}`: `approved` con el monto igual al importe →
  pagada; monto distinto → se registra y NO se marca. Cada aviso queda en
  `FiestaAvisoPago` y el mismo `payment_id` no se procesa dos veces. D9: un
  pago aprobado sobre una reserva ya vencida se toma igual (la persona pagó)
  y, si supera el tope, queda `sobrecupo` para que el sindicato lo resuelva.
- El simulado (`/fiesta/mp-simulado/{id}`, solo con `MP_MOCK=1` y solo para
  el dueño de la reserva) aplica el resultado por el mismo
  `_fiesta_procesar_pago` que el webhook: lo que se prueba es el camino real.
- El QR del ticket es el de la credencial: `qr.codigo_efimero(token)` de 10
  minutos, renovado solo; la puerta valida con `verificar_codigo_efimero`. La
  URL no lleva DNI. El ticket no genera QR hasta que la entrada está
  habilitada (`horas_antes`).
- La puerta lee con `BarcodeDetector` si existe y si no con jsQR 1.4.0
  (Apache-2.0, vendoreado con `ORIGEN.md` y SHA-256); sin cámara, se pega el
  texto. «Elegir cuántas pasan» consulta con `solo_verificar` y recién
  después registra. El ingreso con documento exige motivo y queda con quién y
  cuándo (`FiestaIngreso`).
- Sesiones propias (`sesion_fiesta`, `sesion_fiesta_op`), freno por IP en
  los dos logins, 401 sin sesión en todas las rutas del sindicato, y 404 en
  demo para todo, webhook incluido.

**Diseño.** De gala: noche con luces bokeh en oro, tarjetas en vidrio
oscuro, Cinzel y Playfair Display (OFL, vendoreadas) para los títulos y el
ticket, que es de papel crema con la filigrana de `filigrana.py` encima del
fondo, talón perforado con el QR y «ADMITE N PERSONAS»; las cortesías llevan
la banda «INVITADO ESPECIAL». Todo en tokens `--f-*` de
`static/fiesta/fiesta.css`, para cambiar al modelo del catálogo XSD que elija
SDN sin tocar las plantillas. El logo de SUPARA (celeste y negro, poco
elegante sobre las tarjetas) se pasó a un solo tono en tres versiones.
«Colm3na» no aparece: es el producto del sindicato.

**Queda.** Que SDN cree la aplicación en MercadoPago y cargue
`MP_ACCESS_TOKEN` y `MP_WEBHOOK_SECRET` de prueba en Pruebas (la URL del
webhook es `https://<pruebas>/api/fiesta/mp/webhook`); probar la cámara en un
teléfono real (en Pruebas hay https); el modelo de diseño del catálogo XSD.


## Documento integrador «Colm3na, de punta a punta» (2026-11-12, Plataforma 0.68.02)

Pedido de SDN (por audio): un documento para los nuevos integrantes del equipo y
para funcionarios que no están al tanto, que integre lo ya escrito pero al día,
gráfico y fácil de leer sin perder el criterio técnico, con capturas reales de la
app (escritorio o teléfono), imprimible, HTML autocontenido y en Recursos.

**Cómo se hizo.** Code armó la base (`docs/integrador/`: `estilo.css` claro e
imprimible en A4 con Barlow Condensed y Manrope incrustadas, `COMPONENTES.md`,
`capturas/LISTA.md` y `armar.py`, que junta las partes, arma índice, riel lateral y
glosario e incrusta capturas, fuentes y logo). Ocho redactores en paralelo
escribieron un capítulo cada uno contra el código (fuente de verdad: el código >
CLAUDE.md > HISTORIAL > bitácora > planes > Recursos, varios atrasados); un agente
levantó la app en una base local con la demo, el lote de la UOM y La Bancaria
(`MOCK_EXTRACTOR=1`, sin gastar créditos) y sacó 77 capturas; cuatro editores
recortaron el texto (de ~30.000 a ~24.000 palabras), sacaron lo repetido entre
capítulos (mapa de «dueños» de cada tema) y reescribieron cada pie mirando la
imagen.

**Correcciones que salieron de contrastar con el código** (los documentos viejos
decían otra cosa): los trámites NO crean notificaciones en la bandeja (solo Web
Push, y solo por trámites); hay 13 módulos (7 de origen), 20 secciones de permiso,
17 entradas posibles en el panel, 7 pestañas en la app del afiliado (la primera es
«Mis Recibos») y 118 rutas `/admin` clasificadas; una respuesta del afiliado no
cambia el estado de un trámite; los 600 recibos de la medición son recibos de
prueba del lote de La Bancaria.

**Encontrado de paso en la app**: el aviso de diferencia del resultado del recibo
muestra los importes en formato de EE. UU. («$25,000.00», «$-5,000.00») mientras
la tabla usa el argentino; la pestaña Observabilidad/Planes de `/entornos` muestra
«TypeError: Cannot read properties of null (reading 'value')» cuando falta
configuración.

**Largo**: ~118 páginas A4 (el pedido era 40-60, aceptando más por las capturas):
el glosario va a dos columnas y las capturas de teléfono sueltas flotan al lado del
texto al imprimir. El PDF no se versiona (pesa ~37 MB con las capturas).

**Segunda vuelta (2026-11-13, Plataforma 0.68.03 y 0.68.04).** Respuestas de SDN a las
dudas: versión larga sin PDF; las notificaciones se presentan como domicilio electrónico
(llegan y queda registrado si se leyeron y cuándo); La Bancaria en preparación con un plan
de referencia de ~13 semanas y sin más detalle; Cloudflare y Resend configurados (en
migración a cuentas corporativas); H-0020 cerrado en XSK. Después SDN pidió **sacar
valores, costos y decisiones empresarias** (precios de IA y de Render, comparaciones de
precio entre modelos, la sección «oportunidad» del capítulo 3 y las cuatro capturas con
precios: `x-planes`, `p-modelos`, `p-uso-ia`, `x-laboratorio`) y **mejorar los gráficos**,
que «se entienden pero tienen una apariencia poco profesional». Se escribió una norma
(`docs/integrador/DIAGRAMAS.md`, siguiendo la guía de diagramas técnicos: dibujar el
mecanismo, flechas con nombre, grilla, un solo acento), un diagrama de referencia y un
revisor automático (`revisar_diagramas.js`: textos que se salen de su caja, encimados,
fuera del lienzo, letra chica y colores fuera de paleta). Cinco agentes rehicieron los 31
diagramas con esa norma (dos pasaron a tabla) y todos dan 0 problemas.

**Tercera vuelta (2026-11-13, Plataforma 0.69.01).** Pedido de SDN: sacar la Fiesta
SUPARA del documento; no decir dónde va el logo de Colm3na, porque se va a mover al
pie de las pantallas y más chico (las capturas quedan como están); un sello «Uso
interno · Reservado» como marca de agua que no moleste, en todas las hojas; contar en
las pautas de diseño que se trabaja con XSD y con patrones validados por la
metodología de Emil Kowalski; y que los receptores, que no tienen usuario, entren por
un **link directo con PIN propio**. Se hizo `/documento-integrador`: con
`INTEGRADOR_PIN` cargada muestra una puerta con PIN; el acierto deja un pase firmado
de 7 días atado al PIN vigente (cambiar el PIN corta todos los pases) que abre solo
ese documento, con freno por IP propio, CSP propia (el documento es autocontenido:
fuentes e imágenes en `data:`), `no-store` y `noindex`. Sin la variable, 404. El
sello es un elemento fijo, sin eventos y al 4,5 % de opacidad, centrado con
posición absoluta (con grilla se corría al imprimir); Chromium lo repite en cada
hoja impresa.

**De paso: el ingreso a `/entornos` que fallaba desde el celular** (2026-11-13). Los
registros de Render mostraban fallos por usuario o clave desde el 12/11 a las 10:19.
Un Job de Render de solo lectura confirmó el usuario activo, sin vencimiento ni
reseteos, y un ingreso correcto desde la PC a las 21:09; SDN entró escribiendo la
mayúscula de la clave a mano e informó que se debió a algo tocado horas antes por un
error de ingreso a MercadoPago. Queda anotado en BACKLOG.md.


## Mesa de implementación (2026-11-14, Plataforma 0.70.01)

Pedido de SDN: un menú Implementación en `/entornos` con las herramientas de
la puesta en marcha, un plan general y uno operativo que se pueda seguir
desde ahí, y una ticketera simple para el equipo y el sindicato, con
trazabilidad, sin opciones que haya que explicar. Plan y decisiones en
`PLAN_IMPLEMENTACION.md` (I1–I14, acordadas pregunta por pregunta).

**Cómo se hizo.** Code planificó y coordinó; el trabajo lo hicieron agentes
en paralelo: mockup de tres direcciones (SDN eligió la B en fondo claro),
modelo y motor, acceso, API contra un contrato escrito
(`docs/implementacion/API.md`) mientras otro armaba las pantallas contra ese
mismo contrato, plan general fusionado, y a mitad de camino los códigos y
relaciones que SDN sumó (se decidió hacerlos antes de desplegar, para que el
código de cada cosa naciera con ella y no hubiera que renumerar).

**Lo que encontró el QA independiente** (`docs/implementacion/QA-servidor.md`,
`QA-pantallas.md`), todo de la app y corregido antes del merge:
- Una aprobación se podía aprobar a sí misma por dos caminos (tomándola «en
  curso», o después de cualquier respuesta del otro lado): el permiso miraba
  «a quién le toca» y no «quién la pidió». Regla nueva: la resuelve el lado
  que no la pidió.
- La subida de archivos se recibía entera antes de autorizar (FastAPI parsea
  el multipart antes de correr la ruta): un anónimo podía hacer gastar disco.
- La API del equipo no revisaba que el usuario de plataforma siguiera activo.
- El enlace del mail salía del header `Host`.
- Errores 500 con un NUL en un texto, un id fuera de int4 o una «İ» en un
  código; responder con archivo no era atómico.
- Clonar la Demo a Pruebas excluye `impl*` pero trae `alembic_version`: el
  deploy siguiente intentaría crear las tablas otra vez. Las dos migraciones
  quedaron idempotentes.
- De pantalla: faltaba el botón de exportar, la sesión vencida al enviar
  perdía lo escrito, botones de 38 px en teléfono.

**Decisiones que cerró SDN el mismo día.** Los huecos de numeración delataban
que hubo una nota o un archivo interno (QA-12): lo «solo equipo» pasó a
numerarse aparte (`PE0001-N1`, `AI000001`, I15) y la serie que ve el
sindicato queda corrida. Y la Entrega de archivo (QA-24) la cierra quien la
recibe, con «Recibido, está bien» o «Hay un problema» (I16): el selector de
estado ya no la cierra para ningún lado, y quien la «manda» es quien creó la
tarjeta. **Aceptado**: el título viaja en el asunto del
mail; «Salir» no invalida la sesión del lado del servidor, como en el resto
de la app; el token de cambiar-clave va en la URL, como en `/admin`.

**El plan general.** `recursos/colm3na-plan-general-implementacion.html`
(12 páginas A4) fusiona «Implementación en el sindicato» (2026-09-04) y el
Plan Maestro v1.2 con la regla «ante la duda vale el más nuevo»; qué quedó
afuera de cada uno y los 48 hitos propuestos para La Bancaria, en
`docs/implementacion/diferencias.md`.


## «Creando…» para siempre: Sentry leía el cuerpo antes que la ruta (2026-11-15, Plataforma 0.70.03)

SDN creó la primera tarjeta en Pruebas y el botón quedó en «Creando…». En el
registro de Render el POST no aparecía: uvicorn anota un pedido al terminar,
y este no terminaba. **Origen: la app** (no datos ni configuración), pero solo
visible con Sentry prendido.

main.py prende Sentry antes de crear la app, así que con `SENTRY_DSN` sus
rutas quedan envueltas por la integración de Starlette, que para un pedido
chico lee el cuerpo (JSON o formulario) antes de llamar a la ruta. Las dos
rutas con archivos de la Mesa leen el cuerpo a mano desde la corrección QA-15
(autorizar antes de leer) y armaban un `Request` nuevo sobre el mismo canal:
ese pedido esperaba un cuerpo ya consumido. En local, en el CI y en los
recorridos con navegador no hay DSN, y en los tests que prenden Sentry se
prende DESPUÉS de importar main (rutas sin envolver): por eso pasó todo el QA.

Corrección doble, cada una alcanza sola: `_impl_formulario` usa el mismo
`request` (y toma el formulario ya leído si lo hay), y Sentry va con
`max_request_body_size="never"`, que además es lo que el proyecto ya decía
(los cuerpos no viajan). `test_implementacion_sentry.py` corre los tests de la
API en otro proceso con el DSN puesto antes del arranque y un tope de tiempo.


## Convenio y escalas: la grilla en la base, la consulta, el convenio en fichas y la actualización automática (2026-11-16, Plataforma 0.71.01)

Plan: `PLAN_CONVENIO_ESCALAS.md` (D1 a D25; donde chocan, mandan D13 a D25).
Herramienta de `/entornos` con tres partes: la **escala vigente** del CCT 18/75
(el afiliado elige rama, antigüedad o cargo, título y caja), el **convenio en
fichas** y la **actualización automática de la grilla**. Hecha por agentes
Sonnet coordinados por Code, con desarrollo y QA independiente por bloque (quien
hizo QA no desarrolló). El estado vigente y las reglas están en CLAUDE.md
(«Herramientas → Convenio y escalas», «Estado actual» 51); acá, la narrativa.

**Las brechas del bloque 0 y cómo se resolvieron.** SDN y Code resolvieron los
siete «Abiertos» de a una pregunta (D13 a D23) y después dos correcciones al ver
el producto (D24, D25). Lo que cambió respecto del plan escrito:
- *Estética* (D13): no es un selector abstracto sino La Bancaria de la base de
  Pruebas vista como su afiliado de prueba; el selector queda para validar las
  cuatro combinaciones de modelo y paleta.
- *Palabras prohibidas* (D14): la lista de D4 estaba mal escrita. La regla es de
  tono y de alcance; el test exige que no haya total, suma, veredicto ni
  semáforo, no una lista de palabras. Ante una diferencia entre plan y repo,
  Code pregunta y sugiere.
- *Solo muestra* (D15): no compara importes tipeados ni recibos.
- *ROE* (D16): comunicado por defecto, tabla por tramo si la persona lo carga,
  siempre Referencia.
- *Tabla genérica por convenio* (D17), *modelo de lectura* Sonnet 5.5 (D18),
  *C4 estricta y calibrada con la prueba real* (D19), *dos pasadas por día* (D20),
  *resúmenes redactados por agentes y sin revisar hasta que alguien los apruebe*
  (D21), *cargo jerárquico entra* (D22), *quien resuelve una retenida es el equipo,
  en una página que se muda a `/admin`* (D23).
- *Situaciones provisorias* (D24): tras el QA del convenio se sacó lo dudoso
  («Falleció un familiar» llevaba al 55 y al 59, que tratan la muerte del propio
  agente; ahora solo el 48) y el art. 25 rotula los importes «Zona patagónica,
  según la grilla vigente» aclarando que la grilla no publica los grupos A a D.
- *Sin salida hacia Tu recibo* (D25): al ver la primera captura SDN sacó el
  bloque «¿Querés controlar lo que te pagaron?»; la pantalla cierra con la
  evolución y su texto fijo.
- Brechas técnicas: `grilla_bancaria.py` cargaba los archivos al importarse. Se
  le dio una puerta, `registrar()`, que recalcula la vigente y todas las
  constantes derivadas y no cambia nada si algo viene mal formado; el módulo sigue
  sin importar `db`. Quien hizo `from grilla_bancaria import X` se queda con el
  valor de ese momento (hoy solo el script `cargar_bancaria.py`). La prueba real
  del bloque 6 corre dentro de Pruebas porque la sesión de Code no tiene clave de
  la API.

**Bloque 1: las grillas pasan a la base.** `GrillaSalarial` (migración
`a5c8e1f3b7d2`), semilla desde `data/grillas_bancarias/`, estados `publicada`,
`retenida`, `reemplazada`, `descartada`, y un índice único parcial: una sola
publicada por convenio y período. Hallazgo que condicionó todo lo demás: **JSONB
no conserva el orden de las claves** (las ordena por largo y después alfabéticamente),
así que la calculadora mostraba las ramas, los títulos y las zonas en otro
orden. `_con_orden` las ordena explícito (ramas fijas; títulos y zonas por monto
creciente, como en la grilla firmada). El QA comparó la calculadora antes y
después sobre el producto cartesiano de entradas (rama, categoría, caja,
guardería, Día del Bancario, afiliado, tramo de ROE, títulos y zonas) y dio lo
mismo; encontró la **carrera al publicar** (dos publicaciones del mismo período
a la vez) y que la tabla nueva faltaba en el inventario de `regularizar_cuit.py`
(un test falla si aparece una columna con CUIL sin decidir). Corregido en
`34df5a6`.

**Bloques 2 y 3: el motor de la consulta y las pantallas.** `consulta_escalas.py`
es puro: dada una selección y un período devuelve los conceptos con importe,
etiqueta, nota y fuente, y la evolución. El QA de pantallas
(`test_convenio_escalas_qa.py`) probó entradas hostiles (rama o años de otro tipo,
booleanos, `NaN`, cuerpos que no son JSON, años como texto con signo o guiones
bajos): todo da 400, nunca 500; tipos estrictos en la API. Encontró además el
orden fijo de los títulos, la tarjeta de la grilla sin fecha de publicación ni
PDF, el foco invisible en los dos modelos, el ROE por mes sin forma de quitarlo, la
selección guardada que la grilla nueva ya no admite y el buscador que no
encontraba por número de artículo. Corregido en `3845f55`.

**Bloque 4: el convenio en fichas.** `data/convenios/cct-18-75.json` (62
artículos más las disposiciones transitorias, texto literal) y
`convenio_fichas.py`, puro. El QA encontró resúmenes y mapeos dudosos (el 55 y el
59 bajo «Falleció un familiar») y el art. 25 mostrando importes sin decir de qué
grupo; de ahí D24. Los números de artículo de la maqueta eran de ejemplo: mandan
los del PDF.

**Bloque 5: la actualización automática.** `escalas_fuente` (busca por la
interfaz de WordPress, solo `urllib`, parseo puro probado con las respuestas
reales guardadas en `fixtures/escalas/`), `escalas_lectura` (PDF a imágenes,
una llamada por rama y una más de adicionales, ROE y Día del Bancario, ocho por
mes; la IA recibe la grilla vigente solo como plantilla de estructura, sin
importes), `escalas_controles` (C1 a C6) y `escalas_proceso` (la pasada, el
hilo, los avisos y la vista de estado). Migración `b6d9e2a4c8f1`: la columna del
quinto uso de IA y la tabla `escalanovedad`.

*Hallazgos del sitio real* (los puso la fuente, no el plan):
- el PDF de la grilla no está enlazado como `<a>`: va dentro de un `<iframe
  src="https://labancaria.org/?url=<PDF>&title=...">`, el visor embebido;
- una nota puede traer **dos PDF** (el de las grillas y el texto del acuerdo): se
  elige el que dice «grilla» en el nombre;
- el comunicado de septiembre viene **partido en un `<span>` por dígito**, así que
  hay que juntar el texto antes de buscar el inicial, el ROE y el porcentaje;
- **el apareo es por fecha, no por título**: la nota de grillas del 20-10-26 es la
  de septiembre y la del 11-09-26 es la de agosto, y el período es el MES del
  comunicado. Un salto (llegó octubre y falta septiembre) no se lee: C6 lo
  retendría, y se avisa una vez.

*Verificación del factor con los comunicados reales* (lo que la nota de C4 pedía
medir). El porcentaje del comunicado está redondeado, así que no se controla
contra `anterior × 1,019` exacto sino contra el intervalo de factores que
explica el redondeo al centavo de todas las celdas a la vez:
- agosto → septiembre de 2026 («1,9 %»): el factor cae en
  **[1,01896125322; 1,01896125502]**;
- septiembre → octubre: **[1,0218446609; 1,0218446648]**.
Un solo factor consistente en las ~495 celdas de la grilla, con una rendija de ~2e-9, es
lo que hace de C4 un control fuerte. Se midió que escalan con ese factor los
básicos, conformados, adicionales, montos anuales del ROE y los tres valores del
Día del Bancario; no escalan los coeficientes y años (estructura), la conectividad
(por trimestre) ni, con una duda abierta, los topes `hasta` de los tramos de ROE
(se aceptan iguales o escalados, y el detalle dice cuál pasó).

*Hallazgos del QA de la actualización* (`test_escalas_qa.py`, los defectos abiertos
entraron primero como `xfail`; corregidos en `fa1c7e0`): una conectividad de un
trimestre nuevo 30 veces mayor pasaba los seis controles porque nada la miraba
(ahora un trimestre nuevo retiene siempre); C4 aceptaba un factor flojo
(ahora exige uno único compatible con el redondeo de todas las celdas); el gasto
de IA no se registraba si la respuesta venía mal formada (una lectura que la API
contestó ya se pagó); y corregir una retenida no validaba rutas, valores ni ids.
Aparte: el cartel «actualización pendiente» leía el sitio en vez de lo que vio el
proceso diario (`4f40caa`).

**Qué falta** (también en CLAUDE.md, «Estado actual» 51): la prueba real del
bloque 6 en Pruebas (ensayo de agosto contra la transcripta a mano y carga de
septiembre, con lo que se calibra C4); la acción para marcar un resumen como
revisado (D21), que **no existe todavía**; y el pase a la app del afiliado (D12),
con la vista de estado en `/admin` (D23).

### La prueba real (bloque 6, 2026-11-16, Plataforma 0.71.02 a 0.71.04)

Corrió como Job de Render dentro de Pruebas (la sesión de Code no tiene la clave
de la API), leyendo el log del Job por la API de Render. Cuatro vueltas:

1. **Primer intento del ensayo de agosto: 400 antes de leer.** `tool_choice:
   {"type": "any"}`: Sonnet 5.5 no admite la herramienta forzada. Origen: la
   app. Pasó a `auto` + esquema estricto + la instrucción de llamarla (PR #232).
2. **Segundo intento: las tres ramas se leyeron y la cuarta llamada dio 400.**
   El esquema estricto de «resto» tenía 18 parámetros que pueden ser null y la
   API admite 16. Los adicionales pasaron a viajar como filas clave + importe
   (10 anulables) y un test cuenta el tope (PR #233). Ninguna de las dos cosas
   se podía ver con la IA simulada.
3. **Ensayo de agosto: 622 de 622 celdas iguales a la transcripta a mano, en
   las dos lecturas.** 8 llamadas, 199.128 tokens de entrada y 12.540 de salida
   (unos US$ 0,52 a precio de lista).
4. **Septiembre: retenida con la lectura correcta.** C2, C3, C5 y C6 pasaron;
   C4 falló por dos topes de tramo del ROE a 1 peso del redondeo (el sindicato
   publicó 4.323.405 y 5.188.128; vigente × factor daba 4.323.405,72 y
   5.188.128,85: a veces trunca) y C1 porque el PDF ya no trae la conectividad
   del trimestre junio–agosto. SDN decidió D26 y D27 (PR #234, con QA
   independiente aprobado), se descartó la retenida y la pasada forzada la
   **publicó sola**: 193 importes con un único factor 1,01896125, desvío máximo
   $ 0,0103, exceso 0.

**Octubre entró sola en esa misma pasada** (el sindicato publicó la nota de
grillas ese día) y quedó **retenida por C1**, bien retenida: en el PDF una
firma tapa el básico de Maestranza · Capataz Gral. y la IA devolvió null en las
dos lecturas («se lee 3.?22.194,42») en vez de completar. Todo lo demás pasó
(192 importes con factor 1,02184466, que redondea al 2,2 % del comunicado). El
valor que da el factor para esa celda es 3.622.194,41 o 42: lo resuelve una
persona mirando el PDF desde la vista de estado.

**D28 y D29 (misma tarde, Plataforma 0.72.01).** SDN: esa retención «no debería
trabar nada». La regla dura «nunca se completa un importe» se abrió en un caso
acotado: una celda de importe sin leer en las dos lecturas se completa con
vigente × factor del mes (como mucho 2 por grilla, con todo lo demás en verde y
compatible con la lectura parcial que la IA deja en un campo propio, «3.?22.194,42»).
Y un comentario de la IA dejó de retener por sí solo: octubre traía además una
nota sobre coeficientes tapados en otra tabla que la habría vuelto a frenar. El
QA independiente midió el centavo (193 celdas, una por vez: 181 exactas y 12 a
±0,01, ninguna peor) y encontró que un conformado vacío se completaba aunque el
convenio pudiera haberlo sacado: ahora un conformado solo se completa si hay
lectura parcial que pruebe que hay una cifra.

Con D28 y D29 desplegadas se descartó la retenida y la pasada forzada **publicó
octubre sola**: la IA dejó «3.?22.194,42» en el campo de lectura parcial y el
cálculo dio $ 3.622.194,42. **D30 (Plataforma 0.73.01)**: SDN pidió subir todas
las tolerancias de importe a $ 10. El factor del mes se sigue midiendo al
centavo (si no, una celda tapada se calcularía mal) y lo que se afloja es el
veredicto por celda. El QA midió el costo: un corrimiento de +$ 9 por mes en lo
que el comunicado no ancla se acumula (9 → 57 a los 6 meses → 121 a los 12),
porque cada grilla se compara contra la anterior; quedó dicho como límite. En la
misma tanda, la vista de estado se rehízo en claro: resumen arriba, la retenida
explicada con el campo para cargar el valor, y los seis controles con nombre en
castellano.

## Convenio, segunda versión: consulta con IA y preguntas frecuentes (2026-11-17)

SDN revisó la vista Convenio de la herramienta «Convenio y escalas» y la
descartó: un buscador sin IA solo encuentra búsquedas muy orientadas. Pidió dos
caminos (`PLAN_CONVENIO_ESCALAS.md`, D31 a D37): una consulta con IA muy
restringida, con un modelo barato, y una base de preguntas frecuentes muy
trabajada que después cura el sindicato.

**Las preguntas frecuentes.** Cinco redactores escribieron 138 preguntas desde
el convenio, por bloque de temas. Dos investigadores relevaron la web: ningún
sindicato argentino publica preguntas frecuentes de su convenio (el formato lo
dan el Ministerio de Trabajo y los estudios jurídicos) y afuera los sindicatos
bancarios publican guías cortas por problema. De ahí salieron las prácticas de
forma (pregunta en primera persona, respuesta que abre con sí o no, convenio y
ley separados, un paso concreto al final) y 50 preguntas que un convenio de
1975 no trata (retiro voluntario, metas de venta, teletrabajo, desconexión,
acoso, cierre de sucursales). Un editor consolidó las 138 en 111 y corrigió 13
respuestas contra el texto del convenio.

**La ley estaba desactualizada.** Las citas se habían escrito de memoria y la
LCT fue reformada por la Ley 27.802 (B.O. 6/3/2026). Tres verificadores
contrastaron cada `segun_ley` contra el texto actualizado de argentina.gob.ar y
corrigieron la gran mayoría: aviso de vacaciones (30 días), fraccionamiento,
topes de horas extra (3/30/200), art. 66, recibo, descuentos, preaviso,
indemnización, certificado de trabajo, intimación a jubilarse, asambleas,
huelga en bancos, tercerizados. La base final tiene 149 preguntas en 12 temas,
todas `sin_revisar`. Las dudas de fondo para el sindicato: la tabla de
vacaciones (el art. 48 d está truncado), qué actas integran el texto vigente,
la norma de la jornada bancaria, el Día del Bancario, los aportes vigentes y el
acuerdo de teletrabajo.

**La consulta con IA.** Convenio entero y frecuentes en el prompt, con caché;
no hay búsqueda por fragmentos. El modelo contesta por una herramienta de
esquema cerrado y el servidor decide: sin una cita que exista, o con una forma
que no corresponde, sale una respuesta fija. El QA independiente encontró que
la primera versión dejaba pasar teléfonos, usuarios de red, importes escritos
con palabras, otro alfabeto y leyes ajenas con una cita válida pegada, y que el
tope por IP se salteaba con `X-Forwarded-For`: se endureció la forma y se sumó
un tope global. Después hubo que aflojar donde frenaba frases legítimas de la
ley («tenés derecho», «podés reclamar», «Ley de Sangre (22.990»): medido sobre
los 204 textos de la base, quedan 3 que el filtro frenaría.

**La primera prueba de SDN (mismo día, Plataforma 0.74.02).** Las rechazó: «muy
vagas e inadmisibles», la mayoría abría con «el convenio no lo trata», y la
licencia por nacimiento del padre «está mal». Dos causas. Una de forma: cada
pregunta abría con lo que dice un convenio de 1975, que sobre casi todo lo
actual no dice nada. Otra de fondo: el art. 48 d) de vacaciones remite al
estatuto bancario y se dio por faltante «la tabla»; buscándola apareció que la
Ley 22.425 (1981) derogó ese estatuto y mandó aplicar la LCT, así que la tabla
es la del art. 150 con la mejora del convenio. Para nacimiento no hay acta de
todo el sector: hay acuerdos banco por banco (Supervielle 30 días desde 2019,
Banco Nación 20 desde 2022), que se cargaron aparte como «En tu banco», con
fuente de sindicato y prensa, no de las actas. Se agregó `en_corto` a las 151
preguntas y se sacó de `respuesta` todo lo que solo enumeraba ausencias (76
quedaron sin parte de convenio). Lección: una respuesta fiel a la fuente puede
ser inútil; primero el dato, después la fuente.

## Curado de las preguntas frecuentes (2026-11-18)

Las 119 preguntas del convenio nacieron «sin revisar» y solo se cambiaban
editando un archivo, así que nada podía dejar de ser propuesta. SDN pidió la
pantalla para curarlas (D41). En Render no hay disco persistente: para editar
desde una pantalla las preguntas tenían que pasar a la base, con el mismo
patrón de las grillas (el archivo queda de semilla, el módulo puro recibe lo
vigente por `registrar()`). El sello se consulta en cada pedido y no cada 60
segundos como en las grillas, porque quien cura espera ver el cambio enseguida
en la vista del afiliado.

Lo que encontró el QA independiente y se cerró antes del merge: dos personas
sobre la misma pregunta se pisaban en silencio (había un contador `version` que
nadie usaba; ahora da 409 y la pantalla ofrece traer la última versión); no
había tope del conjunto, y con 200 preguntas al máximo por campo el prompt de la
IA llegaba a unos 800.000 tokens (tope de 200.000 caracteres para lo vigente);
en teléfono el editor tapaba los avisos, así que no se veía ni el «se guardó»;
pasaban caracteres invisibles típicos de pegar desde Word; y se guardaban
enlaces `https://` con host engañoso. Quedó abierto, con test `xfail`: el curado
acepta cifras que el filtro de la IA trata como importe.


## Grilla salarial y convenio pasan a la app del afiliado (2026-11-19, Trabajador 0.63.01, Plataforma 0.76.01)

SDN, con las preguntas todavía por curar: pasar a la app del trabajador lo que
ya está firme, la grilla y el texto del convenio, como módulo habilitable, y
dejar la herramienta de `/entornos` entera mientras tanto. Decisiones D42 a
D48 de `PLAN_CONVENIO_ESCALAS.md`.

- **Módulo y convenio por sindicato.** `grilla_convenio` es opt-in. Qué
  convenio ve un sindicato es un dato de su ficha (`Sindicato.convenio_grilla`),
  elegido por plataforma entre los que existen en `data/convenios/`: la
  herramienta buscaba a La Bancaria por nombre, y eso en la app no se admite.
- **La API del afiliado reusa el motor.** Las rutas de `/entornos` y las de
  `/api/app/grilla/*` llaman a los mismos `_escalas_responder_opciones` /
  `_escalas_responder_consulta`; un test compara las dos respuestas. El
  convenio viaja recortado: artículos por sección, transitorias, cierre y la
  url del PDF, sin resúmenes (están sin revisar), notas ni situaciones.
- **El PDF es copia propia** (D47, elegido por SDN): el oficial de
  labancaria.org guardado en el repo, para no depender de que el sitio
  mantenga el enlace.
- **La pantalla** es un archivo aparte (`static/grilla_app.js`) que se carga
  al abrir la pestaña; `trabajador.html` solo suma el botón y el panel. Una
  hoja por modelo define las variables `--gr-*` desde las del modelo, sin
  colores nuevos. En la tira el rótulo es «Grilla y convenio» (el largo no
  entra en un séptimo del teléfono); el título del panel es el completo.
- **Eliminar en el curado** (D48): un estado, no un borrado. La siembra solo
  inserta si el convenio no tiene filas, así que una eliminada no vuelve.

Hecho por tres agentes en paralelo (backend, frontend, curado) y un QA
independiente contra la app real.

## Mesa de implementación: fechas por fase y proyección del plan (2026-11-26, Plataforma 0.77.01)

**Por qué no había fechas.** El plan general habla de semanas de referencia y
al revisar los 45 hitos de La Bancaria (2026-11-14) SDN pidió dejarlos sin días
ni semanas. El 2026-11-26 pidió una proyección en el tiempo para mostrar, con
fechas tentativas a partir del 1/12, que después se ajusten: las reales se
acuerdan en Preparar y Acordar.

**I18 (decisión de SDN, continúa `PLAN_IMPLEMENTACION.md`).** Cada fase tiene
fecha de inicio y de fin; el proyecto dice si son tentativas o acordadas. El
calendario lineal de 13 semanas desde el 1/12 dejaba la entrega de datos en
Navidad, el entorno de prueba entre las fiestas y el piloto en enero: se eligió
el ajustado. Preparar 1/12 al 4/12, Acordar 7/12 al 11/12, Relevar 14/12 al
23/12, receso, Configurar 4/1 al 29/1, Piloto 1/2 al 12/3, Implementación total
15/3 al 14/5.

**Qué se hizo.** Migración `f7b1d3e5a9c2` (idempotente, como las otras de la
Mesa). `implementacion.calendario` arma semanas de lunes a domingo desde el
lunes de la primera fecha. En `#plan`, arriba de los bloques de las fases, el
bloque «Proyección»: una barra por fase, línea de hoy, chip de tentativas o
acordadas; en teléfono, lista. Edición dentro de «Editar plan».

**Lo que encontró el QA independiente y se corrigió antes del merge.** Una
fecha `9999-12-31` hacía devolver unas 400.000 semanas (14 MB): tope de años y
de 260 semanas. Fechas sin ceros o con cifras de ancho completo se guardaban
tal cual: ISO estricto. Un id de fase repetido ganaba el último en silencio, y
un `acordadas` mal tipado destildaba la marca: los dos dan 400.

**Queda a decidir.** Una fase cuyas fechas pasaron y no tiene hitos hechos se
muestra «Por venir» (¿«Atrasada»?). Al mover el inicio de una fase con «Mover
también las siguientes» no se corre su propio fin.

**«Revisar» (misma fecha, Plataforma 0.77.02).** SDN: una fase que pasó su
fecha de fin sin completarse no dice «Por venir» sino «Revisar», en rojo, con
o sin hitos hechos. Que mover el inicio no corra el fin de la propia fase queda
así por ahora.

## XSII bloque 1: la pantalla, el registro y las decisiones (2026-11-26, Plataforma 0.78.01)

Continúa `PLAN_XSII.md` (que no se edita). Sin IA: estados y paso recomendado
salen del motor.

**Qué se hizo.** Contrato escrito antes (`docs/xsii/API.md`) para que servidor
y pantalla avanzaran a la vez. Motor: `decisiones` pasa a ser una lista por
tarea. Tablas `XsiiDecision`, `XsiiInsumo`, `XsiiMovimiento` (migración
`a4c6e8b0d2f4`). Rutas `/api/entornos/xsii/*` y la página
`/entornos/xsii/{pid}`, por proyecto de la Mesa, con la puerta del equipo
(usuario de plataforma nominal: cada acción necesita un nombre para el
registro, así que el PIN solo no alcanza). Pantalla con identidad propia según
la maqueta 2: Guía, Tablero, Mapa y ficha. Tutorial con capturas reales en
Recursos.

**Decisiones tomadas al construir (más allá de X1 a X20).**
- Una tarea puede tener varias marcas activas; «no aplica» y «completada a
  mano» se excluyen entre sí.
- Confirmar exige que el control pase y que el insumo esté recibido. Completar
  a mano no lo exige: es la válvula de X15.
- Pendiente del bloque 0 resuelto: con datos ya cargados (control en curso, o
  que pasa en una tarea que no es solo confirmación) la tarea no «espera un
  dato»; la ficha avisa que el insumo no está registrado. REC-01 y PAD-01, que
  son solo confirmación, siguen esperando hasta registrar el insumo.
- Insumo: `pedido` o `recibido`, con tarjeta de la Mesa del MISMO proyecto
  opcional. «Demorado» desde los 2 días.
- Los movimientos guardan además la clave del insumo, para que el historial de
  una tarea incluya los de sus insumos.

**Lo que encontró el QA independiente y se corrigió antes del merge.**
Servidor (165 ataques): dos pedidos simultáneos dejaban «completada a mano» y
«no aplica» activas a la vez (candado por tarea y revalidación adentro); un
motivo hecho de caracteres invisibles pasaba por obligatorio; un NUL en el
filtro de movimientos y una tarjeta de 5.000 dígitos daban 500; en demo un id
no numérico respondía 422 y delataba la ruta; se podía confirmar «Padrón
recibido» sin el insumo. Pantalla (navegador contra el servidor real): 4 de 37
flechas del Mapa cruzaban cajas (ahora van solo por pasillos, medido en 0
cruces); el Tablero se cortaba en el teléfono; una tarea resuelta decía «antes
hay que resolver…»; «pedido hace 0 días» figuraba como demorado.

**Queda.** `XsiiInsumo.archivo_id` existe y ninguna ruta lo escribe (bloque
5). «Reclamar en la Mesa» es un enlace: crear la tarjeta desde XSII llega con
el asistente.
## Mesa de implementación: editar una tarjeta, con registro (2026-11-26, Plataforma 0.79.01)

**El problema (SDN).** Una tarjeta creada no se podía corregir: cargó una con
la fecha límite ya pasada y nació vencida. Pidió que el equipo pueda
modificarla y que, para no perder trazabilidad, quede qué tenía y quién lo
cambió.

**I19.** Edita solo el equipo: título, texto del planteo, fase, hito y fecha
límite. No se toca el tipo (el código nace con él, I12), ni el estado ni el
responsable, que tienen su camino. Una aprobación resuelta no se edita. El
registro lo ven los dos lados, porque el sindicato ya había leído la versión
anterior. Sin migración: el evento usa `ImplEvento.detalle`.

**Lo que encontró el QA independiente.** Una tarjeta con un hito de otra fase
(el alta lo admite) no se podía editar ni para cambiarle el título: la
coherencia fase/hito ahora se exige solo si el pedido toca fase o hito. Y el
historial mostraba la clave técnica de la acción y «#1»: se lee en castellano
y por código, en todos los tipos de evento. No halló fuga de lo «solo equipo».

**Queda a decidir.** Editar sube la tarjeta al tope de la lista (cambia la
última actividad). El texto anterior completo queda a la vista del sindicato.
El alta sigue aceptando un hito que no es de la fase elegida.

## XSII bloque 2: «Preguntame» y reclamar un dato (2026-11-27, Plataforma 0.80.01)

Continúa `PLAN_XSII.md` (que no se edita). Contrato en `docs/xsii/API.md`,
sección «Bloque 2» y sus notas de implementación.

**Decisiones de SDN.** Modelo por defecto Sonnet 5.5 (elegible en
`/plataforma`). El bloque, que el plan llamaba «asistente de lectura», incluye
reclamar un dato en la Mesa: es la primera escritura que el asistente puede
proponer.

**Qué se hizo.** `xsii/asistente.py` (genérico: bucle manual de herramientas,
tope de seis vueltas y de 120 s, `tool_choice` en `auto`, validación pura de
la respuesta, modo simulado) y `xsii/proyectos/colm3na/herramientas.py` (siete
herramientas sobre una instantánea del tablero, el texto del sistema, las
preguntas sugeridas por punto). Sexto uso de IA. Rutas de preguntar y de
reclamo. En la pantalla, «Preguntame» se abre en el lugar con sugeridas, campo
propio y respuesta; la propuesta de reclamo es una tarjeta editable.

**Decisiones tomadas al construir.**
- La cifra de la respuesta se controla contra lo que devolvieron las
  herramientas de esa consulta; lo que no pasa, texto fijo del servidor.
- La propuesta de reclamo pasa por la misma validación que la respuesta.
- El reclamo existe también sin IA, con un borrador del servidor.
- Si el insumo ya tiene una tarjeta abierta, el reclamo responde ahí.
- El respaldo ante rechazos del servidor de la API no se activó: en el SDK
  instalado solo existe por un camino beta que no se pudo probar. Un rechazo
  da el texto fijo.

**Lo que encontró el QA independiente y se corrigió antes del merge.**
Servidor (181 ataques): dos reclamos simultáneos de insumos distintos del
mismo proyecto daban 500 por tomar el mismo número de tarjeta (la sesión ya
tenía cargado el proyecto y el `FOR UPDATE` no lo refrescaba: ahora las
funciones de la Mesa releen la fila); la propuesta de reclamo no pasaba por
el control de cifras; seis huecos del validador (cifras de más de 12 dígitos,
miles validados por pedazos, dominios poco comunes, separadores de línea
Unicode, códigos con guion raro, bloques de texto pegados); el tope se miraba
después de calcular todo el tablero. Pantalla (navegador contra el servidor
real): el Play bajaba a mitad del bloque con «Preguntame» abierto; el cuadro
parpadeaba entero en cada pregunta; el modo simulado nunca proponía un
reclamo; el botón decía «Crear» al responder en una tarjeta existente.

**Lo que resistió.** Con padrón, recibos y usuarios cargados, al modelo no le
llega ningún CUIL, nombre, mail ni dato de recibo. Un motivo o un título de
tarjeta que dice «ignorá las instrucciones» viaja solo como dato. Un proyecto
no ve nada de otro. Una falla de la API da un mensaje claro y lo ya gastado
queda registrado.

**Queda.** Probar la primera consulta con la API real en Pruebas. Las cifras
en letras y de un dígito no se controlan. Reclamar desde un proyecto sin
sindicato no se ofrece en la pantalla.

## XSII: la guía más clara (2026-11-27, Plataforma 0.81.01)

SDN probó el bloque 2 en Pruebas y devolvió cuatro cosas: «Preguntame»
funcionaba pero el botón era chico y quedaba al fondo; al avanzar un paso era
difícil volver al anterior o ir al siguiente; la explicación de qué hay que
hacer en cada paso era pobre; y con tanto texto no se destacaba lo principal,
sobre todo cuándo se espera un archivo o un dato del sindicato.

- **Contenido**: `Tarea` (motor, genérico) suma `para_que` y `pasos`; el
  catálogo de Colm3na los trae para las 34 tareas, y cada insumo dice si es
  un `archivo` o un `dato` y qué `formato` se espera. Los textos se
  escribieron leyendo el control de cada tarea y un segundo agente los
  verificó contra los rótulos reales de las pantallas. Viajan en el tablero,
  la ficha y la herramienta del asistente, así «Preguntame» explica con el
  mismo texto.
- **Pantalla**: «Preguntame» amarillo (`--miel`), de 46 px, bajo el título en
  el héroe y en la cabecera de la ficha. Atrás y Adelante redondos a los
  costados del Play (y en la ficha), con «Paso N de M» y «Volver al
  recomendado»; flechas del teclado en la Guía. Bloque «Qué tenés que hacer»
  numerado y banda «Se espera del sindicato» con ícono de documento o dato,
  formato y estado, que conserva todas las acciones de la vieja sección
  «Insumos». Control, «Necesita y destraba», decisiones e historial quedan
  plegados con un resumen de una línea.
- El tutorial se volvió a filmar entero con la pantalla nueva.

## XSII bloque 3: Seccionales y Sede Central desde planilla (2026-11-27, Plataforma 0.82.01)

Primera tarea asistida de XSII y la que fija el protocolo (X19). El plan no
se edita: las decisiones nuevas quedan acá.

- **X21 (SDN)**: una fila sin coordenadas se carga igual, marcada «sin
  ubicar». El panel no deja guardar a mano una seccional sin el punto en la
  puerta, pero el catálogo ya tiene la tarea siguiente (EST-02, Seccionales
  ubicadas en el mapa) para eso, y así la carga no depende de un servicio de
  terceros.
- **X22 (Code, a confirmar)**: una seccional que ya existe no se toca salvo
  que se tilde «Actualizar las que ya existen»; al actualizar, lo vacío de la
  planilla no pisa lo cargado, `ve_todas` nunca baja y las coordenadas se
  conservan mientras el domicilio no cambie. Nunca se borra nada.
- **X23 (Code, a confirmar)**: las coordenadas que trae la planilla quedan
  con precisión `manual`: responde quien las relevó.
- **X24 (Code, a confirmar)**: CSV por archivo o texto pegado, no Excel.

**Cómo quedó.** Una asistida es un módulo (`asistidas/seccionales.py`) con
`describir`, `leer` (pura, sin base), `ensayar` y `cargar`. Las cuatro rutas
son genéricas y la pantalla dibuja lo que manda `describir`, sin textos de
seccionales en el JS. El ensayo no escribe nada, ni un movimiento. La carga
vuelve a parsear con la misma función y exige la huella del ensayo
(SHA-256 del contenido más las opciones). Todo va en una transacción: las
seccionales, el movimiento `asistida_carga`, el insumo `recibido` y el
control. La respuesta dice qué tareas se destrabaron. La carga no confirma la
tarea: eso sigue siendo de una persona.

**Lo que encontró el QA.** Durante el desarrollo, el agente de pantalla
probó contra el servidor real y destapó que el ensayo daba 500 (`json` sin
importar en `main.py`): los tests del servidor llamaban a las funciones y no
a la ruta con multipart real; ahora sí. El QA independiente de servidor
(153 ataques) encontró dos defectos: uno alto, dos proyectos de la Mesa que
apuntan al mismo sindicato y cargan a la vez duplicaban todas las
seccionales, porque el candado era por proyecto y tarea (se sumó un candado
por sindicato y tarea, siempre tomado después del otro); y uno medio, una
fila rechazada «reservaba» su nombre y la misma seccional corregida más
abajo se rechazaba por repetida.

**Límites sabidos.** El número de línea es el de la última línea física del
registro: con un salto de línea dentro de una celda puede no coincidir con
la fila de la planilla. Si el sindicato ya tiene dos seccionales con el
mismo nombre, la carga reconoce una sola. «A-B», «A B» y «A_B» cuentan como
el mismo nombre.

## XSII bloque 4: Padrón desde planilla, columnas como vengan y responsable de la seccional (2026-11-27)

Plataforma 0.83.01, Admin 0.81.01, Trabajador 0.64.01. El plan no se edita:
las decisiones quedan acá.

- SDN confirmó X22 y X24 («Ok, adelante»). **X23 revisada**: SDN mostró su
  archivo de seccionales ya georreferenciadas (63 filas, con columna
  `precision_geo`): si la planilla dice `exacta`, `aproximada` o `manual`, se
  respeta; `aproximada` entra dudosa («confirmala en el mapa»); sin columna,
  las coordenadas quedan `manual`.
- **X25 (Code)**: el padrón se carga con las mismas reglas que «Alta masiva».
  La lógica por fila se sacó de la ruta a `padron_carga.py`; la ruta quedó
  como adaptador. El QA la comparó contra la lógica vieja, congelada dentro
  del test, con 44 listas adversarias en cuatro modos: idéntica, salvo un
  500 que se arregló de paso (un CUIL nuevo repetido en la misma lista con
  mail o fecha).
- **X26 (Code)**: seccional escrita que no existe → la persona entra sin
  seccional y queda dudosa, con el nombre a la vista; con la opción, afuera.
- **X27 (Code)**: 20.000 filas y 5 MB por carga. Medido: ensayo 1,6 s y carga
  13,8 s (la primera versión tardaba 45 s por una consulta por persona; ahora
  las cuentas se traen por lotes de 5.000).
- **Pedidos de SDN en el camino**: que Seccionales reconozca las columnas
  «lo más completo y flexible posible» (el archivo real no se subió al repo:
  trae nombres de personas; hay un ejemplo inventado con su cabecera exacta)
  y que la seccional guarde su responsable.

**Lo que encontró el QA.** Servidor (298 ataques): dos cargas simultáneas
con un CUIL en común, entre dos sindicatos o entre la asistida y el alta
masiva del panel, chocaban al guardar con error 500 (candado global de la
carga del padrón); un byte nulo en la lista o en el responsable daba 500; y
**los datos de una seccional se dibujaban sin escape** en la ficha del panel
(teléfono, WhatsApp, mail, horario, popup del mapa) y en la app del afiliado
(nombre, dirección, horario, teléfono), anterior a este bloque pero que la
carga desde planilla volvía fácil de explotar. Pantalla: no avisaba hasta el
final que faltaban tareas previas; «Dejar afuera estas 300 dudosas» mentía
con el listado recortado; «Qué sigue» no avisaba una diferencia con el total
declarado; el texto pegado viaja como archivo para no chocar con el tope de
1 MB por campo.

**Límites sabidos.** Un byte nulo en otros campos de texto libre del panel
sigue dando 500 (es general, no de esta función). Una fecha con hora en
formato día/mes/año se rechaza como ilegible. El candado de la carga del
padrón es uno solo para toda la plataforma: dos cargas grandes se hacen una
detrás de la otra.

## XSII bloque 4b: Conceptos desde los recibos de muestra (2026-11-28)

Tercera tarea asistida (REC-04) y la última del orden que fijó X19. Antes de
arrancar se le preguntó a SDN qué hace XSII con lo que la IA encuentra, y
eligió **X28: propone y la persona revisa**; los conceptos entran al catálogo
ya revisados, nunca como pendientes. La razón es la de siempre: un concepto
mal clasificado genera diferencias falsas a los afiliados.

**Por qué no es una planilla más.** El protocolo de los cuatro momentos se
mantuvo, pero la entrada cambia: no hay CSV ni huella. El ensayo es la
lectura con IA (cuesta y tarda unos segundos por recibo), así que la pantalla
manda un recibo por pedido, dos a la vez: se ve el avance, un recibo que falla
no pierde a los demás y ningún pedido dura más que una lectura. La carga manda
lo que la persona revisó, en JSON, y el servidor lo valida entero. No se
guarda estado del ensayo: el estado es el catálogo, y por eso se puede seguir
otro día (lo ya cargado no se vuelve a proponer).

**Una sola implementación**, como con el padrón: el cuerpo de
`/admin/aprender` y `/admin/aprender/aplicar` pasó a `conceptos_carga.py` y
las dos rutas quedaron como adaptadores. El QA congeló la lógica anterior en
un test y la comparó con 40 listas al azar por ruta: idéntica.

**Lo que encontró el QA independiente** (todo corregido antes del merge).
Servidor, 98 ataques: una respuesta de la IA que no era un recibo daba 500, y
una de 5.000 líneas con descripciones enormes colgaba el servidor (la
comparación por parecido es cuadrática y corría en el hilo del servidor);
`rubro` como lista daba 500; `/admin/aprender/aplicar` guardaba cualquier
`categoria_sindical`; el formato lo decidía el content-type y no la
extensión; una carga de XSII y un «aplicar» del panel a la vez duplicaban
conceptos; y el recibo simulado traía un CUIT inválido, con lo que la pantalla
no se podía mostrar con la IA simulada. Pantalla, con navegador a 1280 y 390
px: Tablero y Mapa dejaban salir sin avisar con conceptos sin cargar, un aviso
que no se iba, una frase repetida por cada concepto de un empleador con CUIT
inválido y un botón sin foco visible.

**No probado**: la lectura con la API real y con recibos reales (PDF o fotos
grandes), el enmascarado activo con OCR sobre recibos de muestra, Safari y un
teléfono físico. Lo primero hay que mirarlo en Pruebas con los recibos de La
Bancaria.

## XSII bloque 5: la vuelta a la Mesa (2026-11-28)

Hasta acá XSII y la Mesa se tocaban en un solo punto: reclamar un dato creaba
un Pedido. Faltaban las dos vueltas: que lo que el sindicato sube a ese Pedido
sirva en XSII sin bajarlo y volver a subirlo, y que los hitos del plan (que se
tildan a mano y nada vincula con lo cargado, la diferencia 10 del plan) se
enteren de lo que XSII ya sabe.

**X29 (SDN): XSII propone el hito y una persona lo acepta.** Se le ofrecieron
tres opciones (proponer, marcar solo, no tocar los hitos) y eligió la primera:
el sindicato ve los hitos, así que alguien del equipo responde por cada uno.

**Por qué una tabla de vínculos.** Los hitos son texto libre por proyecto y el
plan dice que el catálogo no se arma desde ellos (X5). Entonces el vínculo
hito ↔ tarea es un dato aparte (`XsiiHito`), que el equipo arma con un toque a
partir de sugerencias. Las sugerencias cubren 10 de los 45 hitos de La
Bancaria: los otros 35 son reuniones, acuerdos, nombramientos y el piloto, que
ningún control puede calcular. Cuatro de las diez cubren solo parte de lo que
dice el hito («aprobado por el sindicato», «revisado», «capacitados»): por eso
es una propuesta y no un tilde.

**Archivos.** El insumo ya podía apuntar a una tarjeta; ahora también a un
archivo de esa tarjeta. Las asistidas de planilla lo leen directo, y cada
lectura queda registrada como descarga en la Mesa, igual que si alguien lo
hubiera bajado.

**Lo que encontró el QA independiente** (corregido antes del merge). Servidor,
36 ataques: al cambiar la tarjeta de un insumo quedaba fijado el archivo de la
tarjeta anterior; «Preguntame» aceptaba un código de hito inventado si el
número aparecía en cualquier parte de lo que había visto; y un PDF usado como
planilla contestaba «Falta una columna» en vez de decir que no es una
planilla. Pantalla, con navegador a 1280 y 390 px: después de «Usar este
archivo» la asistida no ofrecía el archivo; seguía ofreciendo uno borrado; la
× que saca una tarea de un hito actuaba con un solo toque; y «enlazar» no se
entendía (pasó a «asociar»).

**Decisiones menores de Code**: un hito desmarcado en la Mesa vuelve a
proponerse; el texto que lee el sindicato por la descarga no nombra a XSII.

## XSII bloque 6: el método (2026-11-28)

`xsii/METODO.md` deja escrito XSII como método, para aplicarlo a otro
producto, con la misma forma que `xsk/METODO.md`. Se escribió DESPUÉS de
construir los bloques 0 a 5 y contrastando cada afirmación con el código, no
con el plan: de ahí salieron dos correcciones (los «ensayos abiertos» y el
campo `acciones` de una tarea existen en el motor y la aplicación no los usa)
y la lista honesta de lo que falta para extraerlo. La sección de lecciones
sale de las correcciones de cada QA en `docs/xsii/API.md`: son los defectos
que se repitieron bloque tras bloque (carreras entre dos pedidos, la salida de
la IA tomada como confiable, entradas hostiles, datos sin escape, el dato de
otro proyecto, textos con jerga), cada uno con la regla que lo evita.

## XSII: textos claros en la pantalla (2026-11-28, Plataforma 0.85.02)

Al escribir el tutorial de XSII para La Bancaria, pensado para una persona
funcional, aparecieron diez textos o comportamientos que había que explicar
en el tutorial porque la pantalla no los explicaba. SDN pidió corregirlos en
la pantalla misma. Solo cambió lo que lee una persona: ninguna clave de la
API, estado ni tabla se renombró.

- **«Insumo» ya no se lee en ningún lado**: es «el dato o archivo del
  sindicato». Los botones pasaron a «Ya lo pedí», «Ya llegó», «Pedirlo en la
  Mesa» y «Borrar la marca», con una línea debajo que dice cuándo va cada
  uno. Los movimientos ya guardados quedan con el texto de antes.
- **Una sola chapa** cuando el control pasa y falta confirmar: «Lista: falta
  que alguien la confirme».
- **Aclaración** (`tarea.aclaracion`, calculada en `vista.py` sin consultas
  nuevas) cuando una tarea está hecha y una previa suya todavía no.
- **Los contadores coinciden**: «4 de 30 tareas resueltas (otras 4 no
  aplican a este sindicato)» y «Paso 7 de 34 (el recorrido incluye las 4 que
  no aplican)».
- **Cada cifra de un control con su frase** (`vista.ETIQUETAS_CIFRA`): «Con
  alcance total» era «Sedes centrales (ven todo el sindicato)».
- **Mapa** con columnas rotuladas («Sin tareas previas», «Después de N
  tareas previas»), línea de ayuda y leyenda completa.
- **Hitos** con contadores que se leen solos, ayuda arriba y el botón
  principal («Marcar como hecho en la Mesa») distinto del secundario.
- **El ensayo dice que es un ensayo**: «Ensayar con el archivo de la Mesa
  (…)» y «El ensayo no guarda nada.» en todas las asistidas.
- **Confirmar con observaciones pide un segundo toque**, con las
  observaciones a la vista. La regla no cambió: se puede confirmar igual.

Test nuevo `test_xsii_textos_claros.py`.

**De paso, el parecido entre conceptos dejó de ser lento** (Admin 0.81.03).
El CI de este cambio falló en el test de las 5.000 líneas de
`test_xsii_bloque4b_qa.py` (38 s contra un tope de 30), que en `main` ya
tardaba 28 s: no era del cambio, era que `validador.buscar_similar`
normalizaba el texto leído otra vez por cada concepto del catálogo y hacía
la comparación completa aunque por largo no pudiera parecerse. Ahora
normaliza una vez y descarta con las dos cotas de `difflib` lo que no puede
llegar al umbral ni superar al mejor. Mismo resultado (4.000 comparaciones
al azar contra la versión anterior, cero diferencias) y el test pasó de 28 s
a 1 s. Lo usan Aprendizaje, Conceptos y la asistida de recibos.

## XSII: navegación siempre a la vista y mini mapa (2026-11-29, Plataforma 0.86.01)

SDN revisó el tutorial de La Bancaria y dos de sus comentarios eran de la
pantalla, no del tutorial: «hay muchas pantallas que no tienen un botón
continuar o regresar y solo tienen salir a entornos, que debiera decir
SALIR», y «debajo de Panorama dibujaría un pequeño grafo como el de Mapa,
solo bolitas con su color y un "Ud. está aquí"».

- **Barra al pie** (`<nav id="x-nav">`, pegada abajo): «‹ Regresar»,
  «Continuar ›» y «Salir». Qué hace cada uno lo decide `navEstado()` según
  dónde está la persona: en la Guía recorre las tareas; en Tablero, Mapa e
  Hitos, Regresar vuelve a la Guía y Continuar abre el paso recomendado; en
  la ficha, Regresar vuelve a la vista de la que se vino; en una asistida,
  van al momento anterior y al siguiente. Continuar nunca ejecuta una acción
  que guarda: del momento «Carga» no pasa, y lo dice. Un botón que no se
  puede usar no desaparece: queda con `aria-disabled` y el motivo, que en
  teléfono se lee en la línea «Para continuar: …».
- **Mini mapa**: las mismas columnas y el mismo orden que la vista Mapa
  (`columnasMapa()` compartida), una bolita por tarea con el color de su
  estado, la actual con aro y el rótulo «Usted está aquí»; tocar una bolita
  abre su ficha. En Tablero e Hitos es una franja plegable y marca el «Paso
  recomendado»; en el Mapa no se repite.
- Los botones «Volver», «Seguir» y «Cerrar» de adentro de cada asistida
  quedaron (los usan los tests y los robots): hacen lo mismo que la barra.
- `.app` pasó de `overflow:hidden` a `overflow:clip` para que la barra
  pegada funcione. Sin cambios en el servidor. Test `test_xsii_navegacion.py`.

## XSII: el control dice quiénes y cuáles (2026-11-29, Plataforma 0.87.01)

SDN preguntó en «Preguntame», parado en «Primer administrador con clave
propia»: «esta tarea está en verde, decime quiénes son los administradores».
La respuesta fue «No puedo decirte quiénes son. El tablero solo guarda las
cantidades, no los nombres». Su observación: quien implementa es del equipo y
tiene que poder saberlo.

Era cierto que el tablero solo tenía cantidades: los controles devolvían
cifras y nada más, y la regla de «Preguntame» era que ningún nombre viajara
al modelo. La regla se afinó: lo que no viaja nunca es el **padrón de
afiliados y los recibos**; los nombres de la **estructura** del sindicato,
que el equipo ya ve en Plataforma o en el panel, sí.

- `Control.detalle`: grupos `{titulo, items, total}` (`grupo_detalle` en
  `xsii/motor/estados.py`, que sanea, corta en 50 items de 120 caracteres y
  guarda el total real para poder decir «y N más»). El motor sigue puro.
- 16 tareas lo llenan, declaradas en `controles.CON_DETALLE`: módulos,
  administradores («Nombre · clave propia» o «todavía con la clave
  inicial», sin CUIL ni usuario de ingreso), seccionales (cuáles son Sede
  Central, cuáles están sin ubicar), áreas y usuarios, conceptos de cuota,
  reglas, grillas, empleadores (razón social), listas, formularios,
  noticias, beneficios, documentos y encuestas. Ninguna suma más de una
  consulta. Afuera a propósito: padrón, recibos de muestra y lo que sale de
  ellos, trámites de personas y envíos.
- La ficha lo dibuja debajo de las cifras, en columnas, plegado a partir de
  8 («Ver todas (N)»).
- «Preguntame» lo recibe en `ver_tarea` y su regla 9 le pide nombrarlos tal
  cual figuran. `validar` no cambió: un nombre con números («Seccional 25 de
  Mayo») pasa porque sale de lo que devolvió la herramienta; una cifra
  inventada sigue cayendo en el texto fijo. Un nombre hostil viaja como
  dato, nunca en el prompt del sistema (hay test).

Duda anotada: REC-03 muestra código y nombre de los conceptos de cuota
sindical; si Aprendizaje hubiera cargado un nombre con un nombre propio
adentro, viajaría. Se saca quitando la tarea de `CON_DETALLE`. Falta mirar
la respuesta con el modelo real en Pruebas (se probó con el simulado).

## XSII: una sola navegación y padrón flexible (2026-11-29, Plataforma 0.88.01)

Decisiones de SDN, tomadas de a una con opciones (y un reto merecido: se las
había mandado todas juntas en una lista).

- **Solo la barra del pie.** La barra «Regresar / Continuar / Salir» había
  quedado conviviendo con lo anterior: «Volver a la guía» y «Atrás /
  Adelante» en la ficha, los círculos a los costados del Play en la Guía, y
  «Volver / Seguir / Cerrar / Listo» adentro de cada carga. Se sacó todo lo
  que era navegar; quedaron las acciones (Ensayar, Cargar, Confirmar la
  carga, No cargar…). Los avisos de conflicto que ofrecían «Volver a
  ensayar» ahora dicen «Para volver a ensayar, usá Regresar». Desde el
  momento «Carga» se vuelve a la ficha con tres Regresar como mucho. Se
  quedan a propósito, porque Regresar no los cubre: «Descartar» de la
  propuesta de «Preguntame», «Cancelar» de asociar hitos y «Volver al
  recomendado».
- **«Para continuar: …» en ámbar**: banda con los tokens de «Se espera del
  sindicato», ícono y texto de 14,5 px; los motivos se acortaron para que
  entren en dos líneas a 390 px.
- **X25 revisada.** Hasta acá XSII cargaba el padrón con las mismas reglas
  que «Alta masiva». SDN eligió que XSII sea más flexible: alcanza con CUIL
  válido y nombre; sin provincia o localidad la persona entra sin domicilio
  y queda marcada «Falta domicilio», y sin mail, «Falta mail» (esto último
  lo agregó SDN a la opción recomendada). `padron_carga.procesar` sigue
  siendo la única implementación y recibe `domicilio_obligatorio`; el panel
  no lo pasa y se comporta igual que antes (el test contra la lógica vieja
  congelada sigue pasando, salvo la fila sin localidad, que ahora difiere a
  propósito). Las marcas salen como dudosas; «dejar afuera las dudosas»
  sigue sacando solo las de seccional desconocida. Probado que el panel y la
  app del afiliado no fallan con domicilio vacío.
- **X26 y X27 confirmadas**: seccional que no existe entra sin seccional y
  dudosa; 20.000 filas y 5 MB por carga.
- **El detalle de «Cuota sindical» se queda** con código y nombre.

Queda: los `capturar.js` de los dos tutoriales usan los botones que se
sacaron; se actualizan al rehacer las capturas.

## XSII: el tutorial interno, con el recorrido completo (2026-11-29, Plataforma 0.88.03)

Cierre del bloque 7 de `PLAN_XSII.md`. El tutorial paso a paso
(`recursos/xsii-tutorial.html`) tenía capturas y textos anteriores a la
navegación única. Se refilmó entero sobre una base descartable
(`cargar_demo.py` + `cargar_lote_uom.py`) y se reescribió `pasos.json`:
27 pasos y 68 figuras, 5,5 MB.

- Paso nuevo «Lo que dice el control: quiénes o cuáles» (los administradores
  nombrados en la ficha y «Preguntame» nombrándolos, simulado).
- «Moverse entre los pasos» muestra la barra Regresar / Continuar / Salir,
  «Paso N de 34» y «Volver al recomendado»; se sumaron el mini mapa y la
  banda ámbar «Para continuar: …».
- El padrón muestra las reglas flexibles: una fila sin localidad entra con
  «Falta domicilio» y una sin mail con «Falta mail»; la planilla de ejemplo
  da 9 válidas, 3 dudosas y 1 rechazada por CUIL inválido.
- El caso de «posponer» pasó a «Política de registro y canal de mail»
  (en esta base «Noticias iniciales» ya está hecha).
- Tono impersonal, sin «insumo» ni referencias a bloques o archivos; aclara
  que no todas las tareas tienen carga asistida.
- `preparar.py admin SID` suma dos administradores inventados para la
  captura del detalle. Las cifras que dependen de la base están en
  `docs/xsii/tutorial/LEEME.md`.

Queda fuera del plan: mirar «Preguntame» con el modelo real en Pruebas.

## XSII: marcar como pendiente y reverificar (2026-11-30, Plataforma 0.89.01)

Pedido de SDN: una ficha que figura como hecha, aun por error, no se podía
volver a pendiente; y faltaba poder correr los controles otra vez.

- **Por qué no alcanzaba «deshacer»**: una tarea sin confirmación queda hecha
  sola cuando su control pasa, y no tenía ninguna decisión que deshacer.
- **`reabierta`** (sin migración: el tipo es texto): motor (`EstadoTarea.reabierta`,
  nunca «hecha» mientras está activa), reglas en `vista.regla_de_decision`
  (`acciones.marcar_pendiente`), `db.xsii_decidir` suelta `confirmada` y
  `completada_a_mano` en la misma transacción, y confirmar o completar a mano
  sueltan `reabierta`. Filtro «Marcadas como pendiente» en el Tablero.
  «Preguntame» ve la marca.
- **Reverificar**: `db.xsii_reverificar`, ruta nueva, barra en la ficha entre
  las acciones y el control. El `antes` que manda la pantalla solo se acepta
  si es un estado del catálogo; nada del cliente se guarda en el movimiento.
- **QA independiente, tres defectos corregidos**: dos usuarios alternando
  inundaban el historial (el freno miraba solo el último movimiento; ahora la
  última reverificación de ESA persona); reverificar no tomaba el candado por
  tarea; y «marcar pendiente» con la pantalla vieja se registraba sobre una
  tarea que otro ya había dejado sin confirmar (ahora revalida adentro del
  candado, 409).
- **A saber**: al quitar la marca, una tarea que estaba confirmada o a mano
  no recupera esa decisión: hay que confirmarla de nuevo. Reverificar una
  tarea «no aplica» se acepta y registra «no pasa». El cartel «Control
  verificado recién» queda hasta la próxima reverificación.

## XSSK: primer lote de arreglos (2026-12-02, Trabajador 0.64.03, Admin 0.81.05, Plataforma 0.91.02)

Cinco controles que salieron de la comprobación del 2026-12-01 y que solo
tocaban código. Desarrollo y QA independiente con agentes; el detalle de qué
motivó cada uno no va en este repositorio (K2 de `PLAN_XSSK.md`).

- **Herramientas de la IA sin forzar.** El asistente de trámites era el
  último módulo que pedía la herramienta de forma obligatoria; los modelos
  más nuevos rechazan ese pedido. Quedó como `escalas_lectura.py` y
  `consulta_convenio_ia.py`: `tool_choice` en `auto`. El QA sumó que una
  propuesta cortada por el tope de salida, o vacía, es un error con su gasto
  registrado y no una propuesta en blanco. `test_tool_choice.py` recorre los
  módulos con `ast` y reconoce el diccionario armado en una variable, con
  `dict(...)` o dentro de un `**extra`.
- **Marca de conexión segura en Pruebas.** `entorno.cookies_seguras()` decide
  la marca `Secure` y el HSTS: `demo` y `prod` siempre, `pruebas` también, y
  siempre que exista la variable `RENDER` (Render la pone en todo servicio),
  para que un `ENTORNO` faltante o mal escrito no deje un servicio publicado
  sin la marca. El problema práctico era el arnés: el CI corre con
  `ENTORNO=pruebas` y `TestClient` habla HTTP, así que unas setenta suites
  dejarían de reenviar la cookie. Se resolvió con `COOKIES_HTTP_EN_PRUEBAS`,
  que ponen `conftest.py` y el hook de sesión, vale solo en `pruebas` fuera de
  Render y se ignora en `demo` y `prod`. Verificado de punta a punta en un
  subproceso con `https://testserver`: se ingresa, la cookie vuelve con la
  marca y el pedido siguiente sigue autenticado. Las 29 cookies de la app
  pasan por `set_cookie_segura`.
- **Claves del Laboratorio de modelos.** Guardar o quitar una clave pide
  sesión nominal de plataforma y deja una fila en `LogPlataforma` (acción,
  quién y proveedor, sin el valor). Cifrarlas en la base queda para un paso
  aparte: pide una clave nueva cargada en Render.
- **Librerías de pantalla copiadas.** `ORIGEN.md` para Leaflet 1.9.4,
  vis-network 9.1.9 y Chart.js 4.4.9, con versión, origen, licencia y SHA-256.
  Los archivos se compararon byte por byte con los paquetes oficiales y
  coinciden. `test_vendoreados.py` es de cierre: un archivo nuevo sin anotar,
  una huella que no coincide o un archivo anotado que no existe lo hacen
  fallar; solo queda exenta una licencia sin extensión o en `.txt` o `.md`.
- **Skills de terceros.** Tabla de SHA-256 en el `ORIGEN.md` de
  `emil-design-eng` e `impeccable` (con sus cuatro subagentes) y `ORIGEN.md`
  nuevo para `frontend-design`, que dice sin vueltas que su commit de origen
  no está registrado. `test_skills_terceros.py` compara. No se tocó el
  contenido de ninguna skill ni los permisos de `.claude/settings.json`.


## XSSK: fichas reservadas y registro privado (2026-12-02, Plataforma 0.92.01)

El repositorio es público y lo no verificado no se detalla acá (K2 de
`PLAN_XSSK.md`). El kit aprendió a vivir con eso.

- **Ficha reservada** (`reservado: si`, `xsk/motor/registro.py`): cabecera
  mínima y cuerpo vacío; cualquier otra clave o texto es un error. Una
  reservada no puede estar `verificado` (al verificarse, el detalle vuelve y
  deja de ser reservada). Riesgo, nivel, plazo y ranking se calculan igual, y
  «bloquea la salida» sale del nivel, así que no hace falta una clave nueva.
  `es_reservado(h)` y `reservados(hallazgos)` son las preguntas del motor;
  el lector completa `titulo`, `test`, `aclaracion` y referencias con valores
  seguros para que nada reviente.
- **Regla del proyecto**: `configuracion.md` con `registro_privado: si` y
  `reservado_desde` hace fallar la lectura ante un hallazgo abierto, o
  encontrado desde esa fecha y sin verificar, que no sea ficha reservada.
- **Página**: la reservada sale como «Hallazgo reservado · <eje>» con una
  marca «Reservado»; una sola línea explica dónde está el detalle. Las
  corridas con resultados que fallan no se publican.
- **Datos**: los cuatro hallazgos que estaban abiertos pasaron a ficha y se
  sumaron catorce fichas nuevas; no se copió detalle a ningún archivo.
  Tests: `test_xsk_reservado.py`.

## Los usuarios iniciales de plataforma nacen sin clave (2026-12-02)

- **Comportamiento**: `db.SUPERADMINS_INICIALES` trae solo usuario y nombre;
  la siembra (`sembrar_superadmins_iniciales` y la migración `f4a2b7c19d05`
  en bases nuevas) deja `clave_hash` vacío, que `auth.verificar_clave` nunca
  acepta, así que no se entra por `/plataforma` ni por `/entornos`.
- **Bases ya desplegadas**: la migración de datos `a8c1e5d3b7f9` vacía la clave
  de quien cumple `creado_por = 'semilla'`, `debe_cambiar_clave` y
  `clave_vence IS NULL` (la clave sembrada vigente: quien eligió la suya tiene
  la bandera en falso y una transitoria puesta por un superadmin siempre lleva
  vencimiento). Idempotente; el `downgrade` no hace nada.
- **Primera clave**: la restablece otro superadmin, o
  `clave_inicial_plataforma.py USUARIO --si --quien NOMBRE` genera una al azar,
  la muestra una sola vez, vence a los 7 días y queda en `LogPlataforma` sin
  el valor (`db.resetear_clave_plataforma`, la misma función del panel).
- **Control**: `test_usuarios_iniciales.py` recorre con `ast` `db.py`, `main.py`,
  `auth.py` y las migraciones y falla si un hasheo recibe un texto literal.
- **Sesión que ya estaba abierta**: completar la cuenta exige una clave
  vigente. Con `clave_hash` vacío, la pantalla y el envío de «completar la
  cuenta» cierran la sesión y vuelven al ingreso (`main._sin_clave_vigente`).

## XSSK: prohibiciones del asistente y fechas de las aceptaciones (2026-12-02)

- **Configuración del asistente** (`.claude/settings.json`): el permiso amplio
  de consola se queda (lo eligió SDN entre tres opciones: sacarlo agrega
  preguntas en cada sesión y, con Python entre lo permitido, protege poco más).
  Se suma `permissions.deny`: leer `.env` (no `.env.example`, que es la
  plantilla), `git push` forzado en sus formas, borrar ramas (`--delete`,
  `origin :rama`, `git branch -D`), `gh api` con DELETE, `rm -rf` sobre la
  carpeta personal, las raíces de disco y `..`, y `sudo rm`. Las prohibiciones
  ganan sobre lo permitido. `test_config_asistente.py` vigila que no se vacíe.
- **Límite dicho**: son patrones sobre el texto del comando; otra forma de
  escribirlo los esquiva. Sirven para que un error no borre ni pise nada caro.
- **Aceptaciones con fecha**: las tres que decían «revisable» o «antes de
  producción» pasan a fecha firme, y el criterio de salida «aceptados
  vigentes» del tablero queda en cumple.

## Solo se lee lo que se reconoce (2026-12-02, Trabajador 0.64.04, Admin 0.81.06, Plataforma 0.92.03)

Todo documento que una persona sube para que lo lea un modelo se reconoce por su
contenido antes de cualquier otro trabajo: `imagenes.tipo_de_documento` mira solo la
cabecera y devuelve `pdf`, `jpeg`, `png` o `webp` (los formatos de `imagenes.FORMATOS_FOTO`
con la misma regla de variantes de JPEG, y `%PDF-` dentro de los primeros 1.024 bytes, como
tolera el lector de PDF); cualquier otra cosa levanta `FormatoNoAdmitido`.

- **Rechazo temprano**: `main._exigir_imagen_manejable` (primer paso de `_preparar_para_ia`,
  antes del `if modo == "apagado"`) da `E-IMAGEN-02` (400, «Ese archivo no es una imagen JPG,
  PNG o WEBP ni un PDF…»). El tamaño se mira por lo que el archivo ES: una imagen admitida
  y enorme sigue dando `E-IMAGEN-01`.
- **Segunda barrera**: `extractor.preparar_imagen` usa la misma función, y el tipo de medio
  que viaja sale del formato detectado; `preparacion.preparar` también normaliza el tipo. Una
  ruta que se olvide del primer paso tampoco puede codificar un formato no admitido.
- **Rutas**: `/api/leer`, `/api/aportes`, Aprendizaje del panel y la tarea asistida de XSII
  (ambos por `_leer_recibo_de_muestra`), recibo de la Afiliación de prueba, Calculadora
  bancaria (`E-IMAGEN-02`), y el banco de pruebas de `/plataforma` y el Laboratorio de
  modelos (que antes daban 422 genérico; ahora `E-IMAGEN-02`, antes de gastar nada).
- **Pruebas**: `documentos_muestra.py` genera archivos mínimos válidos (los tests que subían
  relleno pasaron a usarlo). `test_formato_lectura.py` recorre cada ruta con la IA simulada y
  cuenta llamadas, en los tres modos y con `MOCK_EXTRACTOR=1`, y vigila con `ast` que ninguna
  función nueva codifique bytes a base64 sin estar revisada.
- **Orden del reconocimiento**: primero se prueba si es una imagen admitida y recién después
  se busca la marca de PDF, así una foto válida que trae esa marca en sus metadatos se lee
  como foto. `test_formato_lectura_qa.py` (revisión independiente) cruza unos 45 archivos de
  otros tipos con tres tipos declarados y los tres modos, por cada ruta de lectura, y exige
  que lo que recibe un modelo sea siempre JPG, PNG o WEBP con su tipo real.

## Afiliación en línea por delegado (2026-12-03, Trabajador 0.65.01, Admin 0.82.01, Plataforma 0.93.01)

Pedido de SDN: llevar a la app lo que la herramienta «Afiliación en línea, prueba» de
`/entornos` simulaba. Plan en `PLAN_AFILIACION_ONLINE.md` (A1 a A22), contrato en
`docs/afiliacion/API.md`. Módulo opt-in `afiliacion_online`, apagado por defecto. La
herramienta de prueba queda como estaba y sigue sin guardar nada.

**Tres actores, tres pantallas.**

- **El sindicato marca delegados** en Trabajadores (`Trabajador.es_delegado`, menú «Más» de
  la fila, `POST /admin/trabajador/delegado`). El Admin de Seccional, solo en la suya. Para
  que la marca sirva el delegado tiene que estar activo y tener cuenta con clave
  (`db.afil_es_delegado`).
- **El delegado** ve en `/app` la pestaña «Afiliar» y su acceso en la portada
  (`static/afiliar_app.js`, una hoja por modelo en `static/temas/<modelo>-afiliar.css`). Ahí
  genera un **QR que vence a los 10 minutos** (`GET /api/app/afiliar/qr`): el contenido es
  `/afiliarme/{token}?k=<código efímero>`, con `qr.codigo_efimero` sobre `"afiliar:" + token`,
  así el QR de la credencial no sirve para afiliar ni el de afiliar para la credencial. Ve su
  tope del día y la lista de lo que inició, con el primer nombre y la inicial, sin CUIL.
- **Quien quiere afiliarse** escanea el QR. `GET /afiliarme/{token}` valida el código, deja
  un pase firmado de 60 minutos (`auth.firmar_paso`) y redirige a `/afiliarme`: el enlace del
  QR no queda en la barra. Todo el recorrido es esa página (`templates/afiliarme.html`,
  `static/afiliarme.js`): datos, mail con código de 6 dígitos si hay canal, DNI frente y
  dorso, selfie, recibo, verificación, el texto de aceptación con la cuota del sindicato y la
  firma con el dedo.
- **El sindicato acepta**: la solicitud llega a la pestaña «Afiliaciones» del panel (sección
  de permiso `afiliaciones`, grupo Padrón; `templates/_admin_afiliaciones.html`,
  `static/afiliaciones_admin.js`). Aceptar empadrona, crea la cuenta y manda el mail con el
  enlace para elegir la clave (`/afiliarme/clave`, 7 días, se puede reenviar). La cuenta nace
  nivel 4, origen `afiliacion_online`: la aceptó el sindicato con la identidad verificada.

**La verificación va de lo barato a lo caro y corta apenas algo rechaza** (`POST
/api/afiliarme/verificar`): datos locales (CUIL con módulo 11, DNI contenido en el CUIL) →
recibo con el mismo extractor y el mismo enmascarado de `/api/leer` (CUIL del recibo igual al
declarado, antigüedad dentro del tope) → los cuatro pasos de `identidad.py` (documento,
prueba de vida, cara contra el retrato, RENAPER). Las reglas puras viven en `afiliacion.py`.
Las llamadas a la IA y a Didit se hacen sin una conexión de la base tomada.

**Qué se guarda y hasta cuándo.** `SolicitudAfiliacion` guarda los datos, el resultado de la
verificación, las fotos y la firma, y **el texto exacto que la persona aceptó** (con la cuota
de ese día). Las fotos viven hasta que el sindicato resuelve o 30 días, lo que pase primero
(la limpieza corre al arrancar y al abrir la pestaña del delegado). De un rechazo automático
no se guarda nada de la persona: solo `AfiliacionIntento`, que es además el contador del
tope diario del delegado. Cada apertura de una foto desde el panel queda registrada.
Migración `c1d3e5f7a9b2`, idempotente como todas las posteriores a la Mesa (Pruebas puede
recibir un clonado con la marca de Alembic más vieja y volver a correrlas). Errores
`E-AFIL-01` a `E-AFIL-15`.

**Lo que encontró el QA independiente de servidor y se corrigió antes de fusionar.** Los
topes (por delegado y día, por CUIL y hora, por IP) se anotaban después de gastar, así que
varios pedidos en paralelo pasaban todos: ahora se anotan antes. Un texto con caracteres de
control o invisibles llegaba hasta la base: todo lo que entra se sanea (`fiesta.limpiar`,
que `afiliacion.py` reexporta). Un archivo se tomaba por el tipo que declaraba el navegador:
ahora se reconoce por su contenido antes de cualquier verificación. Sin cuota cargada se
podía llegar a la firma con un texto sin número: ahora no hay QR ni firma (`E-AFIL-12`).
«Ya tiene cuenta» pasó a significar «con clave»: una fila de persona creada por el padrón
de otro sindicato, sin clave, no frena la afiliación ni conserva datos viejos. Un delegado
dado de baja o sin clave dejó de poder generar el QR. Borrar una seccional deja sus
solicitudes sin seccional en vez de fallar. Tests: `test_afiliacion_online.py`, `_rutas`,
`_qa` y `_pantallas`.

**Lo que encontró el QA independiente de pantallas y se corrigió.** Aceptar una afiliación
era un solo clic: ahora pide un segundo paso dentro del modal, que dice qué va a pasar y que
no se puede deshacer, y después avisa a qué mail salió el enlace. El modal no manejaba el
foco: entra al abrir, Tab no sale y al cerrar vuelve al botón que lo abrió. Los datos del
primer paso se validaban recién al final, con las fotos ya sacadas: hay una ruta nueva,
`POST /api/afiliarme/datos`, que valida sin gastar ni guardar nada con la misma función que
`/verificar` (`main._afil_validar_declaracion`), incluido «ya estás afiliado»; pide el pase y
cuenta para el freno por IP. Se podía guardar un texto de aceptación sin el marcador
`{porcentaje}`: ahora se rechaza. Nombre, apellido, teléfono y mail tienen tope de largo y lo
que se pasa se rechaza en vez de truncarse. **Edad mínima de 16 años** (`afiliacion.EDAD_MINIMA`,
la que fija el art. 13 de la Ley 23.551; a confirmar por Legales junto con el texto): menos
que eso se rechaza en los chequeos locales, antes de cualquier gasto. Atrás del navegador
vuelve al paso anterior en vez de sacar de la página, salir con datos cargados avisa, y
recargar después de enviar muestra la pantalla final. `/afiliarme/clave` da sus propios
mensajes en castellano. Los porcentajes van en formato argentino («1,5 %»). Tests:
`test_afiliacion_online_pantallas_qa.py`.

**Lo que queda.** El texto de aceptación es de muestra: lo revisa Legales. Falta probar con
la clave real de Didit y con la cámara de un teléfono, y decidir quién paga las
verificaciones. Las pantallas del panel usan las variables del modelo y no tienen hoja
propia; la página pública va con la marca del sindicato y no cambia con el modelo.

**La marca de delegado, siempre (mismo día, Admin 0.82.02).** Recién mergeado, SDN preguntó
dónde se marca a un delegado y pidió que la marca aparezca esté o no prendido el módulo. Tal
como salió, «Marcar como delegado», la etiqueta «delegado» de la fila y la ruta
`POST /admin/trabajador/delegado` pedían `afiliacion_online`: un sindicato sin el módulo no
tenía cómo decir quiénes son sus delegados. Se sacó esa condición de los tres lugares
(`templates/_padron_filas.html` y la ruta). Ser delegado es un dato de la persona en el
gremio; lo que sigue dependiendo del módulo es lo que el delegado puede HACER con eso: la
pestaña «Afiliar», el QR y la bandeja «Afiliaciones». La ayuda de la etiqueta promete el QR
solo si el módulo está prendido. El alcance por seccional no cambió. Tests en
`test_afiliacion_online_rutas.py` (`test_la_marca_de_delegado_no_depende_del_modulo`).

**El texto que dice la cuota, aceptado (mismo día, Admin 0.82.03).** Probando la
configuración, SDN cargó la cuota y un texto que la decía, y la pantalla contestó «El texto
tiene que incluir {porcentaje}». La regla del QA de pantallas (un texto propio tiene que
llevar el marcador) estaba pensada para que el texto no pudiera omitir la cuota, pero pedía
algo que quien escribe no tiene por qué saber: un marcador. Y la pantalla lo empujaba al
error: el campo arranca vacío y lo único que se podía copiar para editar era la vista previa,
donde la cuota ya está reemplazada por el número. Ahora lo que se exige es que el texto
**diga la cuota** (`afiliacion.dice_la_cuota`): con `{porcentaje}` o escribiendo el mismo
porcentaje que se guarda en ese pedido («2 %», «2,5%», «2.5 por ciento»). Un «12 %» no vale
por un «2 %», y como la cuota y el texto se guardan juntos, cambiar la cuota sin tocar un
texto que nombra la anterior se rechaza: no puede quedar diciendo una cuota vieja. El texto
se guarda como se escribió, no se le cambia nada. El mensaje dice qué número tiene que
figurar. Y hay un botón «Partir del texto de muestra» que lleva la muestra al campo con sus
marcadores (si ya hay texto, pide un segundo toque en el mismo botón: en esa pantalla no hay
diálogos del navegador). Límite sabido: la cuota escrita en letras («dos por ciento») no se
reconoce. Tests: `test_afiliacion_online.py`, `test_afiliacion_online_qa.py`.

## Módulo Eventos (2026-12-03, Trabajador 0.65.01, Admin 0.82.01, Plataforma 0.93.01)

Pedido de SDN: llevar a la app del sindicato lo hecho para la Fiesta SUPARA
(configuración, emisión y control de acceso con QR dinámico), y que lo propio de SUPARA sea
configurable. Plan en `PLAN_EVENTOS.md` (E1 a E22), contrato en `docs/eventos/API.md`.
Módulo opt-in `eventos`, apagado por defecto.

**Se generalizó lo que había.** No hay tablas nuevas de eventos: las `Fiesta*` ganaron
`sindicato_id` (NULL = el evento de la herramienta de `/entornos`, que sigue andando igual)
y lo que estaba fijo pasó a ser dato del evento: nombre, fecha, lugar, foto, precio, tope
general, tope por persona, vencimiento de la reserva, horas antes en que se habilita la
entrada, de quién es (todo el sindicato o una seccional), quién saca entradas y qué modelo
de ticket usa. El motor es el mismo `fiesta.py` y el cobro el mismo `mercadopago.py`.
Migración `d2e4f6a8b0c3`. Las rutas `/fiesta*` solo ven eventos sin sindicato, y las del
módulo solo los del sindicato de la sesión.

**Las pantallas.**

- **Panel**: pestaña «Eventos» (lista y alta) y, por evento, `/admin/eventos/{id}` con
  reservas, cortesías, padrón propio por CSV con ensayo, configuración, operadores y Puerta.
  Estados `borrador` / `publicado` / `finalizado`. Dos secciones de permiso: `eventos`
  (gestionar) y `eventos_puerta` (solo escanear).
- **Quién saca entradas se elige por evento**: los afiliados desde la app (pestaña «Eventos»
  de `/app`, `static/eventos_app.js`, una hoja por modelo; la identidad es el CUIL de la
  sesión y solo reserva un afiliado activo) o un padrón propio del evento (página pública
  `/eventos/{id}`, legajo + DNI, como en SUPARA).
- **La puerta** (`/eventos/{id}/puerta`): usuarios del panel con `eventos_puerta` y
  operadores temporales del evento, que solo escanean. Mismo escáner, mismo ingreso parcial
  y mismo ingreso con documento que la herramienta.
- **El ticket se elige entre 14 modelos** (`ticket_modelos.py`): Gala, el original, más
  trece estilos del catálogo XSD pedidos por SDN (162, 147, 116, 21, 102, 114, 7, 97, 158,
  26, 23, 111 y 101), cada uno con o sin la foto del evento según lo admita. Una hoja por
  modelo en `static/fiesta/tickets/`, tipografías vendoreadas con su licencia, y el QR
  siempre oscuro sobre blanco para que lo lea cualquier cámara. El modelo viste la página
  entera de la entrada; el selector lo muestra en miniatura con los datos del evento.

**MercadoPago es por sindicato y lo carga solo plataforma** (E4, respuesta de SDN: opción A,
«pero también puede haber eventos gratuitos que no pasan al pago»). Un usuario nominal de
plataforma carga el token y el secreto del webhook en la ficha del sindicato
(`/plataforma/sindicato/{id}/mercadopago`, `static/eventos_plataforma.js`); se guardan
cifrados con Fernet (`secretos.py`, variable `SECRETOS_CLAVE`, que no se deriva de
`SESSION_SECRET`) y **no vuelven por ninguna ruta**: la pantalla sabe si están cargadas,
quién las cargó, cuándo, y si la clave de hoy las puede leer (`legibles`). Cada cambio queda
en `LogPlataforma` sin el valor. El webhook es `/api/eventos/mp/webhook/{sindicato_id}` y
valida la firma con el secreto de ese sindicato. **Precio $ 0 = evento gratuito**: la
reserva queda confirmada sin pasar por el pago, y un sindicato sin credenciales solo puede
publicar gratuitos.

**Lo que encontró el QA independiente de servidor y se corrigió antes de fusionar.** Un id
que no entra en un entero de la base daba 500 en cualquier ruta: hay un manejador global
(`numero_fuera_de_rango`) que lo contesta como 404, en toda la app. `precio × tope por
afiliado` podía no entrar en la columna del importe: se rechaza al configurar el evento,
con un mensaje. Las rutas `/fiesta/foto`, `/fiesta/e` y la entrada de la herramienta
servían eventos de un sindicato: ahora solo los que no tienen sindicato. Reservar y emitir
una cortesía llamaban a MercadoPago y al correo con la conexión de la base tomada: se
cierra antes y lo que hay que guardar con la respuesta va en otra sesión. Un afiliado dado
de baja seguía pudiendo reservar. `MP_MOCK=1` valía en cualquier entorno: ya no con
`ENTORNO=prod`. Quitar las credenciales con reservas pendientes de pago las dejaba sin
forma de cobrarse: ahora avisa y pide una segunda confirmación. Borrar una seccional con
eventos fallaba: sus eventos pasan a ser de todo el sindicato. Y los textos con caracteres
de control o invisibles se sanean en la puerta (`fiesta.limpiar`). Tests:
`test_eventos.py`, `_rutas`, `_qa`, `_pantallas`, `test_secretos.py`,
`test_ticket_modelos.py`.

**Lo que encontró el QA independiente de pantallas y se corrigió.** El ticket de un sindicato
sin logo cargado salía con el logo de SUPARA, en los 14 modelos: ahora lleva el nombre del
sindicato en texto, y el logo de SUPARA queda solo en la herramienta. Un pago rechazado
dejaba al afiliado en «Confirmando el pago…»: ahora lo dice y ofrece volver a pagar. Se podía
publicar un evento con la fecha pasada y reservarlo: publicar da 400 y, pasado el día del
evento, no se reserva ni se emiten cortesías (`fiesta.evento_pasado`, `fiesta.dia_pasado`).
Las fechas del módulo llevan el año. Un nombre largo sin espacios rompía la tabla del panel.
El sello «INGRESÓ» tapaba datos del ticket con un título largo: el título se limita a tres
líneas y el sello va sobre el talón. En la puerta, una entrada anulada y una reserva vencida
tienen cada una su texto (`E-EVENTO-04`, `E-EVENTO-05`) en vez de «sin pagar». Precio y topes
con decimales, un tope por afiliado mayor que el general y una cortesía de cero entradas se
rechazan en vez de corregirse en silencio. La ficha de plataforma, con el usuario genérico,
explica de entrada que hace falta un usuario con nombre propio; y si lo guardado no se puede
leer, exige cargar las dos credenciales. Un evento finalizado se sigue viendo, con las
entradas de la persona, y no admite reservas. Las pestañas de la gestión se recorren con las
flechas. Tests: `test_eventos_pantallas_qa.py`.

**Lo que queda.** Generar `SECRETOS_CLAVE` y cargarla en cada entorno, crear la aplicación
de MercadoPago del primer sindicato y probar la cámara de la puerta en un teléfono. Las
pantallas de gestión de un evento conservan el aspecto «de gala» de la herramienta:
llevarlas a Laguna y Noticiero es una segunda vuelta (E10).

## Domicilio laboral del afiliado (2026-12-03, Trabajador 0.66.01, Admin 0.83.01)

**El pedido.** Primer pedido de La Bancaria: que el afiliado pueda tener, además de su
domicilio personal, un domicilio laboral opcional con los mismos campos (su formulario
«Tus Datos» pide el «domicilio de la sucursal»).

**Dónde vive, y por qué no en la persona.** La regla del 2026-09-22 dice que los datos
personales tienen un solo dueño, `CuentaTrabajador`. El domicilio laboral no es un dato
personal: es del empleo, como el CUIT del empleador y la seccional, y una persona en dos
gremios trabaja en dos lugares. Por eso son seis columnas `lab_*` en `Trabajador`
(decisión de SDN). Consecuencia buscada: el panel lo escribe siempre, también cuando
`db.padron_responde_por` es falso y el resto del formulario no se guarda. Si viviera en la
persona, el sindicato no podría cargarle la sucursal a nadie que ya tuviera cuenta.

**Qué se guarda.** `lab_calle`, `lab_numero`, `lab_piso_depto`, `lab_localidad`,
`lab_provincia` y `lab_codigo_postal`, con los topes del domicilio personal
(`geo.normalizar_domicilio_laboral`). Sin mapa, sin coordenadas y sin texto guardado:
`lab_direccion_texto` se arma al leer. Todo vacío es «sin domicilio laboral»; con un
campo cargado, provincia y localidad son obligatorias (`geo.faltan_domicilio_laboral`),
con la misma idea que el domicilio personal: un domicilio a medio llenar no sirve para
agrupar a nadie.

**Las puertas.** `POST /admin/trabajador` (alta y edición; en la edición un campo vacío
borra, porque el formulario llega precargado; el error es `err=domiciliolaboral`) y
`POST /api/perfil` (el afiliado, para el sindicato activo; el error es un 400 con el
motivo). El registro no lo pide: es el momento de menos paciencia de la app y el dato es
opcional; la paridad registro-perfil de `test_datos_personales.py` lo declara como
excepción (`solo_del_empleo`). La alta masiva y la importación XSII quedan para una
segunda vuelta («sucursal en el padrón»).

**La migración** (`e3f5a7b9c1d4`) deja el default `''` en la base, como `es_delegado`: la
versión anterior del código no conoce las columnas, y sin default sus altas de
trabajadores fallarían por NOT NULL durante el deploy o después de un Rollback.

Tests: `test_domicilio_laboral.py`.

## Apellidos y nombres (2026-12-03, Trabajador 0.67.01, Admin 0.84.01)

**El problema.** El alta de trabajadores pedía un solo «Nombre» y cada puerta lo llenaba a
su manera: los lotes y la afiliación en línea guardaban «Juan Pérez», la importación de
padrón y los recibos «Pérez, Juan», y el registro lo que la persona escribiera. Con el
padrón de La Bancaria cargado como «Castro, Claudia», la portada saludaba «Hola, Castro,»:
el saludo tomaba la primera palabra.

**La decisión.** Dos campos, `apellidos` y `nombres`, y el `nombre` de siempre como texto
compuesto «Apellidos, Nombres» (decisión de SDN). Borrar `nombre` habría obligado a tocar
unas 25 consultas (varias en SQL crudo del Panel Sindical), el dato `sistema.nombre` que
ya está guardado en formularios de trámites, el QR de la credencial y unos cien archivos de
test. Manteniéndolo, ninguna lectura cambió: lo que se muestra, se busca y se ordena sigue
siendo `nombre`, y como el compuesto empieza por el apellido, el padrón queda ordenado por
apellido sin tocar un solo ORDER BY.

**Una sola regla de escritura** (`db.guardar_datos_personales`, con `nombre_persona.py`):
con `apellidos` y `nombres` se guardan los dos y se arma el compuesto; con solo `nombre`
distinto del guardado se guarda y se parte únicamente si tiene exactamente una coma con
texto a los dos lados; con el mismo `nombre`, o sin nada, no se toca. **No se adivina**: en
«PEREZ JUAN CARLOS» no hay forma de saber cuál es el apellido. Por eso la alta masiva y la
importación XSII no se tocaron: siguen entregando `nombre`, y la que trae «Apellido, Nombre»
queda partida sola.

**Los datos que ya estaban** (migración `b4d6f8a0c2e5`). Se parten los `nombre` con una
sola coma. Las cuentas nacidas de una solicitud de afiliación aceptada, que guardaron
«nombre apellido» juntos, se parten con los dos campos de la solicitud y pasan a «apellido,
nombre», solo si el texto coincide exacto. El resto queda «sin partir»: `apellidos` y
`nombres` vacíos y `nombre` como estaba. Al abrir la edición de uno así (panel o perfil) los
dos campos llegan con una sugerencia hecha en el navegador (con coma, por la coma; sin coma,
la última palabra como apellido) y un aviso que dice cómo figuraba y pide revisarla. La
sugerencia no se guarda sola: la confirma quien guarda el formulario.

**Las puertas.** Panel (`POST /admin/trabajador`), perfil (`POST /api/perfil`) y registro
(`POST /trabajador/registro`) piden los dos campos y siguen aceptando `nombre`, que es lo
que postean los scripts de carga y los tests anteriores. La afiliación aceptada guarda los
dos campos de la solicitud, así que deja de perderse la separación que la persona ya había
escrito. El primer nombre de los saludos (portada del afiliado, panel, cumpleaños de «Tu
día», respuesta del perfil) sale de `nombre_persona.primer_nombre`.

**La migración** deja el default `''` en la base, por lo mismo que la del domicilio laboral:
la versión anterior del código tiene que poder seguir dando altas durante el deploy o
después de un Rollback.

**Lo que queda.** La alta masiva sigue con una sola columna de nombre (es posicional y
separa por coma, así que ahí no puede entrar «Apellido, Nombre»). Los afiliados «sin partir»
se completan de a uno al editarlos; no hay todavía una pantalla que los liste.

Tests: `test_nombres_apellidos.py`.

## Georreferenciar pendientes no arrancaba (2026-12-03, Admin 0.84.02)

**El problema.** El botón «Georreferenciar pendientes» del padrón (Trabajadores) reclama la
corrida con `db.iniciar_georreferenciacion` y después lanza el hilo. Ese primer paso contaba
los pendientes con SQL crudo sobre `trabajador` (`latitud IS NULL AND localidad != ''`), y
esas columnas ya no están ahí: la migración `a7e3f90b5c21` las mudó a `cuentatrabajador`
cuando los datos personales pasaron a la persona. En Postgres la consulta fallaba con
`UndefinedColumn` y el botón no arrancaba. Se vio leyendo el código el 2026-12-03, relevando
el domicilio para otro cambio; ningún test llamaba a esa función, y `trabajadores_sin_geo`
(la que recorre el hilo) sí se había corregido en la mudanza, por eso pasó de largo.

**El arreglo.** El total ya no sale de una consulta aparte: es el largo de la lista que
devuelve `db.trabajadores_sin_geo`, la misma que camina el hilo. `iniciar_georreferenciacion`
recibe el `alcance` y `geo.georreferenciar_padron_en_segundo_plano` se lo pasa, así que para
un Admin de Seccional el total es el de su padrón y no el del sindicato entero (antes la
barra habría anunciado más de lo que el hilo iba a recorrer). El tope de 2.000 por corrida
también queda igual de los dos lados.

**Revisado de paso.** El resto del SQL crudo que toca `trabajador` (`db.py`, `dashboard.py`,
`esquema.py`, `xsii/proyectos/colm3na/controles.py`) lee solo columnas que siguen en el
empadronamiento o toma el domicilio, el nombre y el mail de `cuentatrabajador`. No apareció
otra consulta con el mismo defecto.

Tests: `test_georreferenciar_pendientes.py` (los siete fallaban antes del arreglo).
