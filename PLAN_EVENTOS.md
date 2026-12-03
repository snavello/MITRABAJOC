# PLAN_EVENTOS.md — Módulo Eventos (entradas con QR y control de acceso)

Acordado con SDN el 2026-12-03. Lleva a la app del sindicato lo que se hizo
para la Fiesta SUPARA (`PLAN_FIESTA.md`, Estado actual 48): configuración del
evento, emisión de entradas y control de acceso con QR dinámico. Lo que era
propio de SUPARA pasa a ser configurable.

Módulo **`eventos`**, opt-in (fuera de `MODULOS_INICIALES`): arranca apagado y
lo prende plataforma por sindicato.

## Decisiones de SDN (2026-12-03)

- **E1. Módulo propio y apagado por defecto**, en la app del sindicato, con
  configuración, emisión y control de acceso. Lo específico de SUPARA,
  configurable.
- **E2. Quién saca entradas se elige por evento**: «Afiliados por la app»
  (pestaña Eventos de la app del afiliado, con su sesión y el padrón de
  Colm3na) o «Padrón propio del evento» (página pública con legajo + DNI contra
  un padrón que se carga para ese evento, como SUPARA). Las cortesías siguen
  para invitados.
- **E3. La puerta**: la operan los usuarios del panel con permiso y, además,
  **operadores de puerta** temporales de ese evento (usuario y clave propios,
  solo escanean).
- **E4. MercadoPago por sindicato, lo carga solo plataforma**: cada sindicato
  cobra en su cuenta; las credenciales las carga un usuario de plataforma en la
  ficha del sindicato, quedan cifradas, no se vuelven a mostrar y cada cambio
  queda registrado.
- **E5. Eventos gratuitos**: con precio $ 0 la reserva queda confirmada sin
  pasar por el pago. Un sindicato sin credenciales cargadas solo puede hacer
  eventos gratuitos.

## Decisiones que definió Code (confirmadas por SDN el 2026-12-03: «ok con tu propuesta»)

- **E6. Se generaliza lo que existe, no se duplica**: mismas tablas `Fiesta*`
  (suman `sindicato_id`), mismo motor `fiesta.py`, mismas funciones
  `db.fiesta_*` y el mismo `mercadopago.py`. La herramienta de `/entornos`
  sigue funcionando sobre su evento (el que no tiene sindicato) hasta que SDN
  la dé de baja; no recibe cambios.
- **E7. Varios eventos por sindicato**, cada uno en `borrador`, `publicado` o
  `finalizado`. Un borrador no lo ve nadie fuera del panel; finalizar cierra
  las reservas y conserva todo.
- **E8. Alcance por seccional**: un evento es de todo el sindicato o de una
  seccional (`FiestaEvento.seccional_id`). Un usuario acotado crea y administra
  solo los de su seccional y ve los generales en solo lectura (mismo criterio
  que los formularios de trámite). En modo «por la app», lo ven los afiliados
  de esa seccional, o todos si es general.
- **E9. Marca del sindicato**: el logo del sindicato reemplaza a los de SUPARA
  en las cuatro pantallas; el texto de la filigrana del ticket
  (`filigrana_texto`) y el rótulo que aparece en el resumen de la tarjeta
  (`descriptor_cobro`, hasta 22 caracteres) son campos del evento, con un valor
  por defecto que sale del nombre del sindicato.
- **E10. Se reusan las pantallas que ya existen**, con su diseño «de gala»:
  administrar un evento es una página propia (`/admin/eventos/{id}`, como el
  Panel Sindical), y la reserva del afiliado y el ticket son las de hoy. Lo
  único nuevo de pantalla es la lista de eventos en la pestaña «Eventos» del
  panel y de la app del afiliado, hecha para los dos modelos de diseño.
  Adaptar las pantallas de gala a Laguna y Noticiero queda para una segunda
  vuelta.
- **E11. Las credenciales se cifran con una clave que vive fuera de la base**:
  `secretos.py` (Fernet) con la variable nueva `SECRETOS_CLAVE`. Sin la
  variable plataforma no puede guardar credenciales (falla cerrado y lo dice) y
  el cobro queda apagado; los eventos gratuitos andan igual. No se deriva de
  `SESSION_SECRET` a propósito: rotar ese secreto no tiene que dejar ilegibles
  las credenciales.
- **E12. `MP_MOCK=1` sigue simulando el cobro** en cualquier sindicato (local,
  Pruebas y Demo), por el mismo camino que el aviso real.
- **E13. Reserva por la app**: la identidad es el CUIL de la sesión
  (`FiestaReserva.cuil`); el tope por afiliado se cuenta por CUIL; el nombre es
  el de la cuenta.
- **E14. En el módulo, los operadores del evento son solo de puerta**. El rol
  `admin` de operador queda para la herramienta vieja: en el módulo, administrar
  es de los usuarios del panel.
- **E15. Dos permisos**: `eventos` (crear, configurar, reservas, padrón,
  cortesías, operadores) y `eventos_puerta` (escanear, buscar, ingreso con
  documento). Grupo nuevo «Eventos» en el armado de áreas.
- **E16. El módulo existe en todos los entornos** (también en la Demo).

## Qué era de SUPARA y cómo queda

| Hoy | En el módulo |
|---|---|
| Un solo evento activo | Varios por sindicato (E7) |
| Logos `logo_supara_*.png` fijos | Logo del sindicato (E9) |
| Filigrana «SUPARA» | `filigrana_texto` del evento (E9) |
| `statement_descriptor: "FIESTA SUPARA"` | `descriptor_cobro` del evento (E9) |
| Credenciales de MercadoPago en variables de entorno | Por sindicato, cifradas (E4, E11) |
| Solo padrón propio con legajo + DNI | Por la app o padrón propio (E2) |
| Siempre con cobro | Precio $ 0 = gratuito (E5) |
| Operadores propios con rol admin y puerta | Panel con permisos + operadores de puerta (E3, E14) |
| Arranque desde `/entornos` | Alta desde la pestaña Eventos del panel |
| 404 en la Demo | Módulo en todos los entornos (E16) |

## Modelo de datos (sobre las tablas existentes)

- `FiestaEvento` suma: `sindicato_id` (NULL = el de la herramienta),
  `seccional_id` (NULL = todo el sindicato), `estado` (`borrador` ·
  `publicado` · `finalizado`), `acceso` (`app` · `padron`), `filigrana_texto`,
  `descriptor_cobro`, `descripcion`, `creado_por`.
- `FiestaReserva` suma: `cuil` y `trabajador_id` (reserva por la app).
- `Sindicato` suma: `mp_token_cifrado`, `mp_secreto_cifrado`, `mp_cargado_por`,
  `mp_cargado_en`.
- `FiestaOperador`, `FiestaPadron`, `FiestaIngreso`, `FiestaAvisoPago`: sin
  cambios de forma.
- `db.fiesta_evento_activo` pasa a mirar solo eventos sin sindicato; las demás
  funciones reciben el evento. `FiestaReserva.cuil` entra al `INVENTARIO` de
  `regularizar_cuit.py`. Las tablas entran al borrado de un sindicato.

## Rutas

```
Panel (/admin; sección eventos, salvo donde dice puerta)
GET  /admin/eventos/lista                       eventos del sindicato, alcance en la consulta
POST /admin/eventos                             alta (nace borrador)
GET  /admin/eventos/{eid}                       la página del evento (pantalla de gala)
GET  /admin/eventos/{eid}/resumen               contadores
GET  /admin/eventos/{eid}/configuracion
POST /admin/eventos/{eid}/configuracion
POST /admin/eventos/{eid}/estado                {estado}: publicar / finalizar / volver a borrador
POST /admin/eventos/{eid}/foto
GET  /admin/eventos/{eid}/reservas   ·  /reservas.csv
POST /admin/eventos/{eid}/reserva/{rid}/anular  ·  /nota
GET  /admin/eventos/{eid}/padron                (solo acceso = padron)
POST /admin/eventos/{eid}/padron  ·  /padron/csv  ·  /padron/{pid}/activo
POST /admin/eventos/{eid}/cortesia
GET  /admin/eventos/{eid}/operadores
POST /admin/eventos/{eid}/operador  ·  /operador/{oid}/activo  ·  /operador/{oid}/restablecer
GET  /admin/eventos/{eid}/puerta/buscar         (sección eventos_puerta)
POST /admin/eventos/{eid}/puerta/qr             (sección eventos_puerta)
POST /admin/eventos/{eid}/puerta/documento      (sección eventos_puerta)

Afiliado por la app (sesión de trabajador + módulo)
GET  /api/app/eventos                           publicados de su sindicato y seccional, con sus reservas
GET  /api/app/eventos/{eid}                     estado: disponibles, mis reservas
POST /api/app/eventos/{eid}/reservar            {cantidad}
GET  /api/app/eventos/reserva/{rid}  ·  POST …/anular
GET  /eventos/ver/{eid}                         la pantalla de reserva (sesión de trabajador)

Padrón propio (pública)
GET  /eventos/{eid}                             login legajo + DNI y reserva
POST /api/eventos/{eid}/entrar  ·  /salir  ·  GET /estado  ·  POST /reservar …

Comunes
GET  /eventos/entrada/{rid}                     el ticket (sesión o ?t=token)
GET  /api/eventos/entrada/{rid}/qr              renueva el QR
GET  /eventos/e/{token}?k=                      verificación pública del QR
GET  /eventos/foto/{eid}
GET  /eventos/pago/vuelta
POST /api/eventos/mp/webhook/{sindicato_id}     aviso de MercadoPago (firma con el secreto de ESE sindicato)
GET  /eventos/mp-simulado/{rid}  ·  POST /api/eventos/mp-simulado/{rid}    solo con MP_MOCK=1

Operadores de puerta (usuario y clave del evento)
GET  /eventos/{eid}/puerta                      login y escáner
POST /api/eventos/{eid}/puerta/entrar  ·  /salir  ·  /clave  ·  /qr  ·  /documento  ·  GET /buscar

Plataforma (usuario nominal)
GET  /plataforma/sindicato/{sid}/mercadopago    estado: cargadas sí/no, quién y cuándo. Nunca el valor
POST /plataforma/sindicato/{sid}/mercadopago    {access_token, webhook_secret} | {quitar: true}
```

Toda ruta con `{eid}` o `{rid}` verifica que el evento sea del sindicato de la
sesión y esté en su alcance; ajeno = **404**. Toda ruta del módulo exige el
módulo `eventos` del sindicato dueño del evento. El contenido del QR pasa a
`/eventos/e/…`; la puerta sigue leyendo también el formato viejo.

## Seguridad

- **Rutas nuevas y su guardián**: panel, `PERMISOS_RUTAS` (secciones `eventos`
  y `eventos_puerta`) más alcance de seccional; afiliado, sesión de trabajador +
  módulo + evento publicado de su sindicato y seccional; padrón propio y
  operadores, sus cookies de siempre (`sesion_fiesta`, `sesion_fiesta_op`) con
  freno por IP; webhook, firma `x-signature` con el secreto del sindicato, falla
  cerrado; plataforma, usuario nominal (el pase de `/entornos` no alcanza).
- **Datos que toca**: padrón (CUIL y nombre en la reserva), DNI y legajo del
  padrón propio, pagos (ids de MercadoPago; nunca datos de tarjeta).
- **Terceros**: MercadoPago (Checkout Pro por redirección, sin SDK).
- **Secretos**: las credenciales de MercadoPago de cada sindicato, cifradas con
  `SECRETOS_CLAVE`. Nunca se devuelven por ninguna ruta, no van al log ni a
  `LogPlataforma` (ahí va quién, cuándo y qué acción). Solo las escribe
  plataforma: alguien del sindicato no puede apuntar la cobranza a otra cuenta.
- **Plata**: el pago se confirma solo por el aviso de MercadoPago (o el
  simulado), nunca por la URL de vuelta; el importe tiene que coincidir; el
  mismo pago no se procesa dos veces; nunca se pierde un pago (reglas de
  `PLAN_FIESTA.md` D9, sin cambios). Un aviso de un sindicato no puede marcar
  una reserva de otro.
- **QR**: efímero de 10 minutos, firmado, como hoy.
- **Activo afectado** (relevamiento XSK): padrón y cobranza del sindicato.

## Qué NO se hace ahora

- Entradas nominales, ubicaciones, varios precios o tipos de entrada.
- Devoluciones desde Colm3na (se hacen desde MercadoPago, como hoy).
- Lista de espera, descuentos, códigos promocionales.
- Que el delegado opere la puerta desde su app.
- Rediseño de las pantallas de gala a los dos modelos (E10).

## Bloques

1. Modelo, migración, `secretos.py`, `mercadopago.py` con credenciales por
   parámetro, funciones `db.fiesta_*` generalizadas, rutas y tests de servidor.
   Contrato en `docs/eventos/API.md`.
2. Pantallas: pestaña «Eventos» del panel y de la app (dos modelos), las
   pantallas de gala parametrizadas (marca, rutas), puerta de operadores y el
   bloque de MercadoPago en la ficha del sindicato de `/plataforma`.
3. QA independiente (servidor y pantalla) y correcciones.

## Agregado de SDN (2026-12-03, mismo día): modelos de ticket

- **E17. El ticket se elige entre modelos preconfigurados**, por evento, en la
  configuración. Son estilos del catálogo XSD llevados a la forma de un
  ticket, en este orden: 162 Eléctrico laguna, 147 Noticiero índigo claro,
  116 Oro sueco, 21 Pop, 102 Precisión, 114 Aluminio, 7 Tapa, 97 Impulso,
  158 Eléctrico sobrio con un flúor, 26 Cine, 23 Estadio, 111 Esfera y
  101 Hipercoche. Más «Gala», el de siempre, que queda por defecto. El
  catálogo es `ticket_modelos.py` (puro); la hoja de cada uno,
  `static/fiesta/tickets/<clave>.css`. `FiestaEvento.modelo_ticket` (vacío =
  Gala); un valor fuera del catálogo no se guarda.
- **E18. Con o sin foto**: cada modelo tiene su versión con la foto del evento
  y su versión sin ella. Se elige por evento (`FiestaEvento.ticket_con_foto`)
  y solo se dibuja con foto si además hay una subida.

Definido por Code, a confirmar:

- **E19. El modelo viste la página entera de la entrada** (fondo, ticket,
  botones), no solo el recuadro: un ticket claro sobre el fondo de noche de
  Gala quedaría fuera de lugar. No cambia la reserva, la puerta ni el panel.
- **E20. El QR va siempre oscuro sobre blanco pleno**, con su margen, en todos
  los modelos: lo primero es que la puerta lo lea.
- **E21. Las tipografías de cada modelo van vendoreadas** en `static/fonts/`
  con su licencia (la app no carga nada de afuera). Solo baja la del modelo
  elegido.
- **E22. El selector muestra cada modelo como un ticket en miniatura** con los
  datos del evento, dibujado con la misma hoja que el ticket real, y deja
  verlo en grande antes de guardar.

## Ajustes del QA y de la revisión (2026-12-03, no cambian las decisiones)

- **E19 a E22**: SDN las vio con las capturas de los catorce modelos y las dio
  por buenas («todo ok, seguí»). «Con o sin foto» (E18) es un interruptor por
  evento, no dos listas de modelos.
- **E4, quitar las credenciales**: si hay reservas pendientes de pago vigentes
  en eventos del sindicato, plataforma recibe un aviso con la cantidad y tiene
  que confirmar de nuevo. El estado suma `legibles`: credenciales guardadas que
  la `SECRETOS_CLAVE` de hoy no puede leer cuentan como no cargadas para cobrar.
- **E5, importe**: `precio × tope por afiliado` no puede pasar de
  $ 2.147.483.647; se rechaza al guardar la configuración.
- **E6, la herramienta vieja no ve lo del módulo**: las rutas `/fiesta*` solo
  atienden eventos sin sindicato (foto, entrada y verificación incluidas).
- **E8, borrar una seccional**: sus eventos pasan a ser de todo el sindicato.
- **E12, `MP_MOCK`**: no vale con `ENTORNO=prod`.
- **E13, quién reserva por la app**: solo un afiliado activo en el padrón del
  sindicato.
- **El cobro y los mails salen con la conexión de la base ya devuelta**: la
  reserva descuenta el cupo en su transacción, se cierra, y recién ahí se habla
  con MercadoPago o se manda el mail de una cortesía.
- **Del QA de pantallas**: el logo de SUPARA queda solo en la herramienta (un
  sindicato sin logo muestra su nombre en el ticket); un evento con la fecha
  pasada no se publica y, pasado su día, no admite reservas ni cortesías; un
  evento finalizado se sigue viendo con las entradas de la persona; las fechas
  llevan el año; precio y topes son enteros y el tope por afiliado no supera al
  general; en la puerta, anulada (`E-EVENTO-04`) y vencida (`E-EVENTO-05`)
  tienen su propio texto.
