# Afiliación en línea por delegado — contrato del servidor

Bloque 1 de `PLAN_AFILIACION_ONLINE.md` (A1 a A22). Es lo que necesitan las pantallas del bloque 2. Todo en `main.py`, sección «Afiliación en línea por delegado»; reglas puras en `afiliacion.py`; datos en `db.py` (`afil_*`).

Errores: JSON `{"detail": "...", "codigo": "E-AFIL-xx"}` (más `campos` en E-AFIL-08 de `/verificar`). Un id de otro sindicato o fuera de alcance es **404**, nunca 403.

## Códigos `E-AFIL-*`

| Código | HTTP | Cuándo |
|---|---|---|
| E-AFIL-01 | 403 | Sin pase, pase vencido/falso, o el delegado ya no está habilitado |
| E-AFIL-02 | 409 | El CUIL ya está activo en el padrón del sindicato |
| E-AFIL-03 | 409 | Ya tiene una solicitud enviada (pendiente) |
| E-AFIL-04 | 429 | El delegado llegó a su tope diario de verificaciones |
| E-AFIL-05 | 200* | Verificación rechazada (*viaja dentro de la respuesta de `/verificar`, no como error HTTP) |
| E-AFIL-06 | 409 | Referencia de solicitud inválida, ajena, vencida o ya firmada |
| E-AFIL-07 | 422 | Código de mail incorrecto o vencido |
| E-AFIL-08 | 422 | Datos incompletos o inválidos (con `campos`) o falta aceptar |
| E-AFIL-09 | 409 | La solicitud ya fue resuelta |
| E-AFIL-10 | 422 | Seccional de destino inválida o fuera del alcance |
| E-AFIL-11 | 410 | Enlace de clave usado, vencido o inválido |
| E-AFIL-12 | 409 | El sindicato no dejó lista la función (sin cuota o sin `DIDIT_API_KEY`) |
| E-AFIL-13 | 422 | Falta confirmar el mail (canal de mail prendido) |
| E-AFIL-14 | 422 | Clave de menos de 8 caracteres o que no coincide |
| E-AFIL-15 | 429 | Demasiados intentos (freno por IP o por CUIL y hora) |

Además `E-IDENT-01` (CUIL con verificador inválido) en `/verificar`.

## Delegado (sesión de trabajador + módulo `afiliacion_online` + tilde `es_delegado`)

401 sin sesión · 403 módulo apagado o no es delegado.

- `GET /api/app/afiliar/estado` → `{habilitado, motivo, sindicato, usados_hoy, tope_diario, qr, vence_en}`. `qr` (SVG) y `vence_en` (segundos, 600) solo si `habilitado`. `motivo` dice por qué no: usuario inactivo, sindicato sin cuota configurada, sin `DIDIT_API_KEY`.
- `GET /api/app/afiliar/qr` → `{qr, vence_en}` (renovar antes de `vence_en`). 409 `E-AFIL-12` si no está habilitado. El QR codifica `{URL pública}/afiliarme/{token}?k={código}`; el código está firmado sobre `"afiliar:"+token` (el QR de la credencial no sirve acá ni al revés).
- `GET /api/app/afiliar/solicitudes` → `{solicitudes: [{nombre: "Juan P.", fecha: "AAAA-MM-DD", estado: "enviada"|"aceptada"|"rechazada"}]}` — las que originó este delegado; sin CUIL/DNI/mail; las `verificada` no figuran.

## Persona (pública; pase de 60 min en la cookie `pase_afiliacion`)

- `GET /afiliarme/{token}?k=` → 303 a `/afiliarme` con la cookie de pase; si el QR no vale (vencido, inventado, del otro tipo, delegado de baja, módulo apagado) → 303 a `/afiliarme?e=qr` (o `?e=frenado` tras muchos fallos). La **página `/afiliarme`** es del bloque 2: sin pase, debe decir «pedile el QR a tu delegado».
- `GET /api/afiliarme/estado` → `{sindicato:{nombre,logo,logo_v,color_base,color_primario,color_acento}, pasos, meses_recibo, antiguedad, cuota_pct, disclaimer, canal_mail, listo, sandbox, pase_minutos}`. `disclaimer` es el texto FINAL (porcentaje y sindicato ya puestos). `listo=false` → no se puede verificar (E-AFIL-12). 403 `E-AFIL-01` sin pase.
- `POST /api/afiliarme/mail/codigo` `{mail}` → con canal prendido `{ok, canal:true, pista, token}` (el `token` viaja al confirmar); con canal apagado `{ok, canal:false}` y el mail queda sin confirmar. Un solo código vivo por mail; cupos en E-REGISTRO-03.
- `POST /api/afiliarme/mail/confirmar` `{token, codigo}` → `{ok, mail, mail_token}`. `mail_token` (60 min) se manda en `/verificar` y solo vale para ese mail y ese delegado.
- `POST /api/afiliarme/datos` `{cuil, dni, nombre, apellido, nacimiento, genero, telefono, mail, mail_token, provincia, localidad}` → `{ok:true}`. Valida el paso de datos SIN gastar ni guardar nada, con la misma función que `/verificar` (`_afil_validar_declaracion`): formato y topes (nombre y apellido 80, teléfono 30, mail 120, provincia y localidad 80: lo que se pasa se rechaza, no se trunca), CUIL con módulo 11 (`E-IDENT-01`), mail confirmado si hay canal (`E-AFIL-13`), edad (mínimo 16 años, máximo 100; fecha futura o anterior a 1900 rechazada con el mensaje de qué corregir) y, aparte, 409 `E-AFIL-02` (ya afiliado) / `E-AFIL-03` (ya tiene solicitud). 422 `E-AFIL-08` con `campos: {campo: mensaje}`. Pide el pase vigente (403 `E-AFIL-01`). Cada 409 cuenta para el freno por IP de la afiliación (`E-AFIL-15` cuando se pasa): contestar «ya está afiliado» serviría para averiguar CUIL en masa.
- `POST /api/afiliarme/verificar` — multipart: archivos `selfie`, `frente`, `recibo` (obligatorios) y `dorso`; campos `cuil, dni, nombre, apellido, nacimiento (AAAA-MM-DD), genero (M|F), mail, mail_token, telefono, provincia, localidad`. Corre barato → caro y corta al primer rechazo. Respuesta 200:
  `{fases:[{clave,estado,chequeos,ms}], resultado: "aprobable"|"revisar"|"rechazar"|"error", puede_firmar, motivos, llamadas_pagas, ms, recibo:{periodo,empleador,meses}, solicitud, disclaimer}`.
  - `aprobable`/`revisar` → `puede_firmar=true`, trae `solicitud` (referencia firmada, 60 min) y `disclaimer`. La solicitud queda `verificada` (todavía no existe para el sindicato) y se descarta a las 24 h si no se firma.
  - `rechazar` → `puede_firmar=false`, `codigo:"E-AFIL-05"`, `mensaje`. **No se guarda nada de la persona** (solo el intento).
  - `error` (no se pudo leer el recibo) → `puede_firmar=false`: pedir otra foto. La lectura llegó a la IA, así que **cuenta** para el tope diario del delegado y el del CUIL por hora, como cualquier intento que llega a una llamada paga.
  - Antes de gastar: nombre, apellido, teléfono, provincia y localidad sin caracteres de control (NUL incluido) y provincia/localidad de hasta 80 caracteres, si no 422 `E-AFIL-08` con `campos`; el tipo de selfie, frente, dorso y recibo sale del contenido (JPG, PNG, WEBP o PDF; la selfie no admite PDF), si no 400 `E-IMAGEN-02` (o `E-IMAGEN-01` por píxeles).
  - Nada de lo que declaró (CUIL, DNI, nombre) vuelve en la respuesta.
  Antes de gastar: 403/422/409/429 con los códigos de arriba. 422 de datos trae `campos: {campo: mensaje}`.
- `POST /api/afiliarme/firmar` `{solicitud, firma: "data:image/png;base64,...", acepto: true}` → `{ok, estado:"pendiente", mail:"j***@dominio", mensaje}`. Guarda la firma y el momento; el texto y el porcentaje que quedan son los que devolvió `/verificar` (se congelan ahí: es lo que la persona leyó, aunque el sindicato los cambie después). `solicitud` es la referencia de `/verificar`. Fallas: 409 `E-AFIL-06`, 409 `E-AFIL-12` si el sindicato ya no tiene la función lista (cuota en 0 o sin texto; la solicitud sigue `verificada`), 422 si falta `acepto` o la firma no tiene trazo.

## Elegir la clave (enlace del mail de aceptación, token firmado de 7 días)

- `GET /api/afiliarme/clave?t=` → `{valido: bool, sindicato}`. Sin datos de la persona.
- `POST /afiliarme/clave` `{t, clave, repetir}` → `{ok:true, ir:"/ingresar"}`. 422 `E-AFIL-14` clave corta/distinta; 410 `E-AFIL-11` enlace usado/vencido/inválido. Deja la cuenta en nivel 4 (`afiliacion_online`) y empadronamientos registrados. La **página `GET /afiliarme/clave`** es del bloque 2 (el enlace del mail apunta a `/afiliarme/clave?t=...`). No abre sesión: la persona entra por `/ingresar`.

## Panel (`/admin`, sección `afiliaciones`, módulo prendido; 403 si no)

- `GET /admin/afiliaciones/lista?estado=pendiente|aceptada|rechazada&q=&pagina=` → `{filas:[{id,nombre,cuil,estado,resultado,creada,enviada,resuelta_en,seccional,seccional_id,mail_confirmado}], total, pagina, paginas, por_pagina, conteos:{pendiente,aceptada,rechazada}}`. Recorte por seccional en la consulta; nunca lista las `verificada`. Hace la limpieza perezosa.
- `GET /admin/afiliaciones/{id}` → detalle: `{id, estado, resultado, datos:{cuil,dni,nombre,apellido,nacimiento,genero,mail,mail_confirmado,telefono,provincia,localidad}, fases, recibo:{periodo,empleador,cuit_empleador,meses}, disclaimer_texto, cuota_pct, enviada, resuelta_en, resuelta_por, motivo, seccional_id, seccional, delegado:{id,cuil,nombre}, delegado_activo, trabajador_id, tiene_firma, imagenes:[{tipo,mime,bytes}], vistas:[{quien,cuando,tipo}]}`.
- `GET /admin/afiliaciones/{id}/imagen/{tipo}` (`dni_frente|dni_dorso|selfie|recibo`) → el archivo como descarga (`Content-Disposition: attachment`, `no-store`). Solo mientras está **pendiente**; cada apertura queda en `vistas`. 404 si ya no está.
- `GET /admin/afiliaciones/{id}/firma` → PNG de la firma (queda para siempre).
- `POST /admin/afiliaciones/{id}/aceptar` `{seccional_id?}` (JSON, puede ir `{}`) → `{ok, estado:"aceptada", mail_enviado, cuenta_existente}`. Una transacción: empadronamiento (seccional del delegado o la elegida **dentro del alcance de quien acepta**; E-AFIL-10 si no), `fecha_afiliacion` = hoy, cuenta de la persona SOLO si no tenía clave (una cuenta existente no se toca), borra las fotos. Manda el mail con el enlace de clave (sin enlace si ya tenía cuenta). `mail_enviado=false` si el canal está apagado.
- `POST /admin/afiliaciones/{id}/rechazar` `{motivo}` (obligatorio, interno) → `{ok, estado:"rechazada", mail_enviado}`. Mail neutro sin motivo; fotos borradas.
- `POST /admin/afiliaciones/{id}/reenviar` → reenvía el mail (enlace nuevo) de una aceptada cuya persona aún no eligió clave. 409 `E-AFIL-09` si no está aceptada, `E-AFIL-11` si ya tiene clave.
- `GET /admin/afiliaciones/configuracion` (**solo Super Admin**) → `{cuota_pct, disclaimer, meses_recibo, tope_diario, texto, muestra, tope_texto, didit}`; `texto` es el texto final con la plantilla actual, `muestra` el de muestra.
- `POST /admin/afiliaciones/configuracion` (**solo Super Admin**) `{cuota_pct (0-100, acepta coma), disclaimer (≤4000, con {porcentaje} y {sindicato}), meses_recibo (1-36), tope_diario (1-500)}` → `{ok}`. Un `disclaimer` propio tiene que **decir la cuota** (`afiliacion.dice_la_cuota`): con `{porcentaje}` o escribiendo el mismo `cuota_pct` de ese pedido como porcentaje («2 %», «2,5%», «2.5 por ciento»); si no, 400 con `campos.disclaimer`. Con `cuota_pct` inválido solo vuelve ese error. `cuota_pct = 0` apaga el QR del sindicato.
- `POST /admin/trabajador/delegado` (form: `trabajador_id`, `es_delegado` = `1`/vacío; sección `trabajadores`; **no depende del módulo**: la marca se pone, se ve y se quita con `afiliacion_online` apagado) → `{ok, es_delegado}`. 404 si la persona es de otro sindicato o fuera del alcance de quien lo pide (un Admin de Seccional solo la suya).

## Para las pantallas (qué falta más allá de este contrato)

- El **tilde** de delegado necesita que `/admin` → Trabajadores sepa el estado actual: `Trabajador.es_delegado` **no está** todavía en `db.padron_del_sindicato` ni en `/admin/trabajadores/lista` (no toqué esas consultas ni `admin.html`); hay que sumarlo a la fila.
- La pestaña **Afiliaciones** necesita saber si el usuario es Super Admin (para mostrar «Configuración»): usar lo mismo que ya usa Apariencia.
- Las páginas `GET /afiliarme` y `GET /afiliarme/clave` no existen en este bloque (el servidor solo redirige a ellas).
- La pestaña «Afiliar» del delegado en `/app` y el acceso en la portada dependen de `GET /api/app/afiliar/estado` (403 = no mostrar la pestaña).
- Los avisos del canal de mail apagado: `canal_mail=false` en `/api/afiliarme/estado` → la pantalla no pide código y avisa que el mail quedó sin confirmar.

## Notas de contrato (segunda pasada)

- **Delegado habilitado** = marcado delegado, activo y con cuenta con clave en la app (`CuentaTrabajador.clave_hash`); ya no depende de `Trabajador.registrado`.
- **Panel**: un id de solicitud o de trabajador fuera del rango de 32 bits es 404; `seccional_id` de `aceptar` tiene que ser un entero positivo de 32 bits (o vacío = la del delegado), si no 422 `E-AFIL-10`; `q` de la bandeja y `motivo` del rechazo se limpian de caracteres de control (el motivo sigue siendo obligatorio).
- **Fotos**: se borran a los 30 días de firmadas también al arrancar la app y en `GET /api/app/afiliar/estado`, no solo al abrir la bandeja.
