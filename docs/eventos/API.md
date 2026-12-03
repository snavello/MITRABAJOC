# Eventos: contrato del servidor (bloque 1)

`PLAN_EVENTOS.md` manda en el qué; esto es el contrato de las rutas para quien
hace las pantallas (bloque 2). Todo JSON sale con `Cache-Control: no-store` salvo
la foto y las páginas. Un error con código lleva `{"detail", "codigo"}`; los demás,
`{"detail"}`. Código: sección «Eventos» al final de `main.py` (helpers `_ev_*`).

## Reglas que valen para todas

- **El evento ajeno es 404, nunca 403**: de otro sindicato, de otra seccional (fuera
  del alcance) o inexistente. La única excepción es **escribir sobre un evento
  general siendo un usuario acotado: 403** (`sinpermiso`; el general se ve en solo
  lectura, E8).
- **Ids imposibles = 404**: un id en la URL o en el cuerpo que no sea un entero
  positivo de hasta 2.147.483.647 (incluido el `sindicato_id` del webhook y de las
  credenciales) da 404, nunca 500.
- **Textos sin caracteres de control**: nombre, lugar, dirección, leyendas,
  descripción, filigrana, nombre y leyenda de una cortesía, legajo y nombre del
  padrón (a mano y por CSV), nombre del operador, nota, motivo y las búsquedas `q`
  se limpian antes de usarse (la descripción conserva los saltos de línea). Un
  obligatorio que queda vacío da 400 (en el alta del padrón, 422 `E-FIESTA-11`).
- **Números hostiles** (`Infinity`, `NaN`, `1e999`, texto, listas) en precio, topes,
  horas y minutos: 400. Un `seccional_id` que no es un id posible: 422.
- **El importe siempre entra en la base**: `precio × tope_por_afiliado` no puede pasar
  de 2.147.483.647 (400 al guardar la configuración); una reserva cuyo importe no
  entre da 400 antes de insertar.
- **Módulo `eventos` apagado**: panel y app dan **403**; las rutas públicas
  (`/eventos/*`, `/api/eventos/*`) dan **404**.
- **Estados** (`estado`): `borrador` (solo el panel lo ve), `publicado`, `finalizado`
  (se ve, no recibe reservas ni cortesías: `E-EVENTO-01`). Transiciones permitidas:
  borrador→publicado, publicado→finalizado, publicado→borrador (solo sin reservas
  pendientes o pagadas, 409). Cualquier otra: `E-EVENTO-03` (400). Publicar exige
  nombre y fecha y, si `precio > 0`, cobro disponible (credenciales del sindicato o
  `MP_MOCK=1`; si no, 409). **Publicar un evento cuya fecha ya pasó** (el día, en hora de
  Buenos Aires) da 400; reservar o crear una cortesía para un día pasado da `E-EVENTO-01`.
  El dict del evento trae `pasado` y su `fecha_texto` lleva el año.
- **Cobro**: `mp_modo` = `apagado` | `real` | `mock`. Un sindicato sin credenciales
  de MercadoPago (token **y** secreto del webhook) está `apagado` aunque las variables
  `MP_*` del entorno existan; `MP_MOCK=1` simula para todos. Precio 0 = gratuito: la
  reserva nace `pagada` y no pasa por el cobro. Precio > 0 con cobro apagado:
  `E-FIESTA-05`.
- **Errores de la reserva** (los de siempre): `E-FIESTA-02` sin cupo general,
  `E-FIESTA-03` pasa el tope por afiliado, `E-FIESTA-04` MercadoPago no respondió
  (la reserva se anula), `E-EVENTO-01` el evento no está publicado o ya pasó. En la puerta: `E-EVENTO-04` entrada
  anulada y `E-EVENTO-05` reserva vencida (antes ambas caían en `E-FIESTA-09`).
  La configuración y las cortesías rechazan con 400 decimales, `tope_por_afiliado` mayor que
  `tope_general` y cantidades menores a 1.
- **Evento**: `db.fiesta_evento_dict` →
  `{id, nombre, fecha_hora, fecha_texto, lugar, direccion, url_mapa, leyenda_ticket,
  precio, tope_por_afiliado, tope_general, horas_antes, minutos_vencimiento,
  leyenda_cortesia, foto, sindicato_id, seccional_id, estado, acceso, descripcion,
  filigrana_texto, descriptor_cobro, gratuito, modelo_ticket, ticket_con_foto}`.
  `modelo_ticket` sale siempre **normalizado** (un valor raro de la base = `gala`).
- **Reserva (pública, la ve su dueño)**: `{id, numero, tipo, legajo, dni, nombre,
  cantidad, importe, estado, creada, vence, pagada_en, mp_estado, ingresados,
  ultimo_ingreso, leyenda, entrada_habilitada, entrada_desde, horas_antes, vence_en,
  url_entrada, url_pago, init_point}` (sin `nota`, `sobrecupo` ni `emitida_por`).
  `url_entrada` = `/eventos/entrada/{id}` si está pagada; `url_pago` = el checkout
  (en mock, `/eventos/mp-simulado/{id}`) mientras esté pendiente.
- **Reserva (panel)**: la anterior más `nota`, `sobrecupo`, `emitida_por`, `cuil` y
  `url_entrada` con `?t=<token>` (sirve sin sesión).

## Panel (`/admin/eventos…`, sesión del sindicato)

Guardián: `exigir_sindicato` + `PERMISOS_RUTAS` (fail-closed). Sección `eventos`,
salvo `puerta/*` que es `eventos_puerta`. «Esc.» = escritura (403 si el evento es
general y quien pide está acotado).

| Ruta | Entrada | Salida |
|---|---|---|
| `GET /admin/eventos/lista` | — | `{eventos:[evento + {propio, seccional, contadores}], seccionales:[{id,nombre}] (las de su alcance), puede_general, mp_modo, modelos_ticket}` |
| `POST /admin/eventos` | JSON: `nombre`, `fecha_hora` (AAAA-MM-DDTHH:MM), `lugar`, `direccion`, `precio` (def. 0), `tope_por_afiliado` (4), `tope_general` (1000), `horas_antes` (24), `minutos_vencimiento` (30), `acceso` (`app` por def.), `seccional_id` (vacío = la suya si está acotado, general si no), más los opcionales de configuración | `{ok, evento}`; nace `borrador`. 400 datos, 403 seccional ajena, 422 seccional de otro sindicato |
| `GET /admin/eventos/{evento_id}` | — | HTML `fiesta_sindicato.html` (ver «Páginas») |
| `GET …/resumen` | — | `{evento, contadores, mp_modo, puede_editar}` |
| `GET …/configuracion` | — | `{evento, mp_modo, modelo_ticket, ticket_con_foto, modelos_ticket:[{clave,numero,nombre,foto}], puede_editar}` |
| `POST …/configuracion` Esc. | JSON del formulario completo: `nombre`, `fecha_hora`, `lugar`, `direccion`, `leyenda_ticket`, `leyenda_cortesia`, `precio` (0..100.000.000), `tope_por_afiliado`, `tope_general`, `horas_antes`, `minutos_vencimiento`; opcionales: `acceso`, `modelo_ticket`, `ticket_con_foto` (bool), `descriptor_cobro` (22), `filigrana_texto` (24), `descripcion`, `seccional_id` (solo el administrador general) | `{ok, evento}`. Valida **todo antes de guardar**: 400 número/fecha/nombre, **422** `modelo_ticket` inexistente o `ticket_con_foto` que no es bool, 422 `acceso`/seccional inválidos, 409 cambiar `acceso` con reservas |
| `POST …/estado` Esc. | `{estado}` | `{ok, estado}`; `E-EVENTO-03`, 409 (datos incompletos, sin cobro, con reservas) |
| `POST …/foto` Esc. | multipart `archivo` (se achica, perfil `publicacion`) o `quitar=1` | `{ok, foto}`; 400 sin imagen o imagen inválida |
| `GET …/reservas` | `estado`, `tipo`, `q`, `ingreso` (`todas`…) | `{reservas (hasta 1000), total}` |
| `GET …/reservas.csv` | los mismos filtros | CSV `;` con BOM |
| `POST …/reserva/{reserva_id}/anular` Esc. | — | `{ok}`; solo pendiente o cortesía pagada (409) |
| `POST …/reserva/{reserva_id}/nota` Esc. | `{nota}` | `{ok}` |
| `GET …/padron` | `q` | `{padron:[{id,legajo,dni,nombre,mail,activo}], total}`; 409 si `acceso != padron` |
| `POST …/padron` Esc. | `{legajo, dni, nombre, mail}` | `{ok, nuevos, actualizados}`; `E-FIESTA-11` |
| `POST …/padron/csv` Esc. | multipart `archivo` (≤ 2 MB), `confirmar=1` para escribir | `{ensayo, filas, nuevos, actualizados, errores:[{linea,motivo}], muestra}` |
| `POST …/padron/{padron_id}/activo` Esc. | `{activo}` | `{ok, activo}` |
| `POST …/cortesia` Esc. | `{nombre, dni, cantidad, leyenda, mail}` | `{reserva_id, url_entrada (con ?t=), mail_enviado}` |
| `GET …/operadores` | — | `{operadores:[{id,usuario,nombre,rol,activo,debe_cambiar_clave}]}` |
| `POST …/operador` Esc. | `{usuario, nombre, clave_inicial (≥6)}` | `{ok, operador}`; **el rol siempre es `puerta`** (E14) |
| `POST …/operador/{operador_id}/activo` Esc. | `{activo}` | `{ok, activo}` |
| `POST …/operador/{operador_id}/restablecer` Esc. | — | `{ok, clave}` (transitoria, se ve una vez) |
| `GET …/puerta/buscar` | `q` | `{reservas:[reserva panel-lite]}` |
| `POST …/puerta/qr` | `{token, k}` o `{texto}`, `cantidad?`, `solo_verificar?` | `{ok, registrado, …}` o, en verificar, `{registrado:false, reserva, ya_ingresados, faltan}`; `E-FIESTA-07/08/09` |
| `POST …/puerta/documento` | `{reserva_id, motivo, cantidad?}` | `{ok, …}`; 400 sin motivo |

La puerta del panel no exige escritura: un usuario acotado puede escanear también un
evento general. El nombre que queda en el ingreso es `panel: <nombre del usuario>`.

## Afiliado por la app (sesión de trabajador + módulo)

Guardián: sesión firmada (401) → sindicato activo (403 «Elegí tu sindicato») → módulo
(403) → evento `publicado`, `acceso = app`, de su sindicato y de su seccional o general
(404 si no). Un afiliado con `Trabajador.activo = false` en ese sindicato: 403 en toda
la app de Eventos. El tope por afiliado se cuenta por CUIL.

| Ruta | Salida |
|---|---|
| `GET /api/app/eventos` | `{eventos:[estado]}` |
| `GET /api/app/eventos/{evento_id}` | `estado` = `{evento, afiliado:{nombre,legajo:""}, disponibles_generales, disponibles_mias, reservas:[reserva], mp_modo}` |
| `POST /api/app/eventos/{evento_id}/reservar` `{cantidad}` | gratuito: `{reserva_id, gratuita:true, init_point:"", url_entrada}`; con cobro: `{reserva_id, init_point}` |
| `GET /api/app/eventos/{evento_id}/reserva/{reserva_id}` | reserva (404 si no es suya) |
| `POST /api/app/eventos/{evento_id}/reserva/{reserva_id}/anular` | `{ok}`; 409 si no está pendiente |
| `GET /eventos/ver/{evento_id}` | HTML `fiesta_afiliado.html`; sin sesión, 303 a `/ingresar` |

**Desvío del plan**: la reserva va bajo el evento (`/api/app/eventos/{evento_id}/reserva/{reserva_id}`)
y no en `/api/app/eventos/reserva/{rid}`: así el chequeo de evento, módulo y
seccional es el mismo de todas las rutas y no hay una ruta que busque por `rid` suelto.

## Padrón propio (público; cookie `sesion_fiesta`, freno por IP)

Solo para eventos `acceso = padron`, no borrador, con módulo (todo lo demás, 404).

| Ruta | Entrada → salida |
|---|---|
| `GET /eventos/{evento_id}` | HTML `fiesta_afiliado.html` |
| `POST /api/eventos/{evento_id}/entrar` | `{legajo, dni}` → `{ok, nombre}` + cookie; `E-FIESTA-01` (no dice cuál falló), `E-REGISTRO-05` (freno) |
| `POST /api/eventos/{evento_id}/salir` | `{ok}` |
| `GET /api/eventos/{evento_id}/estado` | `estado` (401 sin sesión) |
| `POST /api/eventos/{evento_id}/reservar` | igual que la app |
| `GET /api/eventos/{evento_id}/reserva/{reserva_id}` · `POST …/anular` | igual que la app |

## Comunes (sin PIN)

| Ruta | Notas |
|---|---|
| `GET /eventos/entrada/{reserva_id}?t=` | El ticket. Dueño por sesión de la app (CUIL), por sesión de padrón o por `?t=<token>`; otro: 404; sin sesión ni token: 303 a `/ingresar`. Pendiente: 303 a su reserva. Plantilla `fiesta_entrada.html` |
| `GET /api/eventos/entrada/{reserva_id}/qr?t=` | `{svg, vence_en, url_verificar}`; `E-FIESTA-06` fuera de la ventana, `E-FIESTA-09` si no está pagada |
| `GET /eventos/e/{token}?k=` | Verificación pública del QR (`fiesta_verificar.html`); sin código válido no muestra a quién pertenece |
| `GET /eventos/foto/{evento_id}` | Pública si está publicado o finalizado; un borrador, solo con sesión del panel de ese sindicato; si no, 404 |
| `GET /eventos/pago/vuelta?reserva=&estado=` | 303 a `/eventos/ver/{eid}#reserva-{id}` (app) o `/eventos/{eid}#reserva-{id}` (padrón); `/` si no la encuentra |
| `POST /api/eventos/mp/webhook/{sindicato_id}` | Firma `x-signature` con el secreto **de ese sindicato** (401 si no hay o no coincide); el pago se consulta con el token de ese sindicato; una reserva de otro ámbito es «reserva inexistente» |
| `GET /eventos/mp-simulado/{reserva_id}` · `POST /api/eventos/mp-simulado/{reserva_id}` `{resultado: aprobar\|rechazar\|pendiente}` | Solo con `MP_MOCK=1` y nunca en `ENTORNO=prod` (si no, 404); dueño de la reserva; mismo camino que el webhook; `{ok, estado, resultado, vuelta}` |

## Puerta de operadores (cookie `sesion_fiesta_op`, freno por IP)

Evento no borrador, con módulo. Un operador solo opera **su** evento (la cookie lleva
el id del evento; otro evento: 401). Mientras `debe_cambiar_clave`, todo da 403.

`GET /eventos/{evento_id}/puerta` (HTML `fiesta_sindicato.html`), `POST /api/eventos/{evento_id}/puerta/entrar`
`{usuario, clave}` → `{ok, rol, nombre, debe_cambiar_clave}` (`E-FIESTA-10`),
`…/salir`, `…/clave` `{actual, nueva (≥8), repetir}`, `…/qr` y `…/documento` (igual
que en el panel), `GET …/buscar?q=`.

## Plataforma (usuario **nominal**; ni el pase de `/entornos` ni el genérico alcanzan)

| Ruta | Notas |
|---|---|
| `GET /plataforma/sindicato/{sindicato_id}/mercadopago` | `{cargadas, token, secreto, legibles, cargado_por, cargado_en, cifrado_disponible, modo}`. `legibles` es falso si hay credenciales guardadas que no se pueden descifrar con la `SECRETOS_CLAVE` de hoy (hay que volver a cargarlas). Nunca el valor |
| `POST /plataforma/sindicato/{sindicato_id}/mercadopago` | `{access_token, webhook_secret}` (un vacío no pisa el anterior; ≤ 500 caracteres) o `{quitar:true}` (con reservas pendientes de pago vigentes en eventos del sindicato: **409** con la cantidad, salvo `{quitar:true, forzar:true}`) → igual que el GET con `ok`. Sin `SECRETOS_CLAVE`: **503 `E-EVENTO-02`** y no se guarda nada. Queda en `LogPlataforma` (`mp_guardar` / `mp_quitar`, quién y cuándo, **nunca el valor**) |

## Páginas: variables de contexto

Las páginas reusan las plantillas de gala sin tocarlas; el bloque 2 las parametriza.
Además de lo de siempre, todas las del módulo reciben:

- `modulo: True`, `marca: {id, nombre, logo_url}` (`logo_url` = `/logo/{id}?v=…` o `""`),
- `web` (prefijo de las páginas: `/eventos`, o `/admin/eventos` en el panel) y
  `api` (prefijo de la API de ESE evento: `/api/eventos/{id}`, `/api/app/eventos/{id}`
  o `/admin/eventos/{id}`),
- según la página: `app: True` (reserva por la app), `puerta: True`, `panel: True`
  (en el panel, `operador = {usuario:"", nombre:"panel: …", rol:"admin", debe_cambiar_clave:False}`),
  `api_simulado` (en el checkout simulado).

Las plantillas siguen escritas contra `/api/fiesta/*` y `/fiesta/*`: hasta que el
bloque 2 las lea de `api` y `web`, las pantallas del módulo no funcionan en el
navegador (las rutas sí).

### Ticket: variable `ticket` (E17, E18)

Solo `GET /eventos/entrada/{id}` la recibe; `/fiesta/entrada/{id}` (herramienta vieja)
**no**. Además siguen `filigrana` (el SVG, con el texto del evento), `url_renovar`,
`url_verificar`, `qr_svg`, etc.

```
ticket = {
  modelo:          "gala" | clave del catálogo (normalizada),
  con_foto:        ticket_modelos.usa_foto(modelo, evento.ticket_con_foto, hay_foto),
  foto_url:        "/eventos/foto/{eid}?v=<largo>"  o ""   # "" si no hay foto
  logo_url:        "/logo/{sid}?v=<largo>"          o ""
  logo_alt:        nombre del sindicato,
  volver_url:      "/eventos/ver/{eid}" (app) | "/eventos/{eid}" (padrón) | ""   # "" en cortesías
  filigrana_texto: evento.filigrana_texto o, por defecto, el nombre del sindicato en mayúsculas,
  renovar_url:     "/api/eventos/entrada/{rid}/qr" (+ "?t=…" si entró por token)
}
```

`foto_url` viene aunque `con_foto` sea falso (la pantalla decide si la dibuja).

## Credenciales y variables nuevas

`SECRETOS_CLAVE` (clave Fernet, `python -c "import secretos; print(secretos.generar_clave())"`):
vive fuera de la base, se lee en cada llamada y **no se deriva de `SESSION_SECRET`**. Si
se pierde o se cambia, las credenciales guardadas quedan ilegibles (el cobro de esos
sindicatos pasa a `apagado` y plataforma las vuelve a cargar). Dependencia nueva:
`cryptography`.

## Para quien hace las pantallas, además de esto

- El módulo existe en todos los entornos (E16), a diferencia de `/fiesta`.
- `GET /api/app/eventos` no lista los `finalizado`, pero el detalle, la reserva y
  `/eventos/ver` de uno finalizado responden (se puede ver la entrada); reservar da `E-EVENTO-01`.
- Guardar credenciales de MercadoPago exige las dos (token y secreto) y 400 si las guardadas
  no se pueden leer con la clave actual.
- Tras `reservar` con cobro, redirigir al `init_point`; al volver, sondear
  `…/reserva/{id}` hasta que `estado` deje de ser `pendiente` (el pago lo confirma
  solo el aviso, nunca la URL de vuelta).
- La herramienta vieja (`/fiesta*`) no se tocó: sus eventos no tienen sindicato y su
  webhook ya no toma reservas del módulo.
