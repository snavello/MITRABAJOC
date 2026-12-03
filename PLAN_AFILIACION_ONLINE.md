# PLAN_AFILIACION_ONLINE.md — Afiliación en línea por delegado

Acordado con SDN el 2026-12-03. Lleva a la app la herramienta «Afiliación en
línea, prueba» de `/entornos` (Estado actual 54): un **delegado** muestra un QR
desde su app, una persona **no afiliada** lo escanea, completa el proceso desde
su teléfono y la solicitud llega al sindicato, que la acepta o la rechaza.

Módulo **`afiliacion_online`**, opt-in (fuera de `MODULOS_INICIALES`): arranca
apagado y lo prende plataforma por sindicato.

## Decisiones de SDN (2026-12-03)

- **A1. Módulo propio y apagado por defecto**, separado del de Eventos.
- **A2. Lo usa el delegado**: el trabajador que el sindicato marcó como
  delegado ve la función en su app.
- **A3. QR dinámico → enlace con token → el proceso completo** (datos, foto
  del DNI, verificación de identidad con la selfie y recibo de sueldo), que hoy
  existe como herramienta de prueba.
- **A4. Acepta el sindicato**: toda solicitud llega a una bandeja
  «Afiliaciones» del panel; una persona la acepta o la rechaza. Al terminar el
  proceso se le dice a la persona que la aceptación le llega al mail.
- **A5. Las fotos se guardan solo hasta resolver**: DNI, selfie y recibo quedan
  mientras la solicitud está pendiente, para que quien revisa pueda mirarlas;
  al aceptar o rechazar, o a los 30 días sin resolver, se borran. La firma, los
  datos declarados, lo leído del recibo y el resultado de cada verificación
  quedan.
- **A6. La cuenta nace con la aceptación**: el mail de aceptación trae un
  enlace para elegir la clave de la app. Antes de eso no existe ninguna cuenta.
- **A7. Disclaimer transitorio antes de enviar**: la persona acepta que el
  envío implica la aceptación voluntaria del proceso de ley y del descuento de
  la cuota sindical del X % del sueldo. El texto lo va a revisar Legales; se
  pone uno de muestra.

## Decisiones que definió Code (confirmadas por SDN el 2026-12-03: «ok con tu propuesta»)

- **A8. El delegado es un tilde en Trabajadores** (`Trabajador.es_delegado`).
  Lo ponen el Super Admin y el Admin de Seccional (este, solo en su seccional).
  Para mostrar el QR el delegado tiene que estar activo y registrado.
- **A9. El QR vence a los 10 minutos y se renueva solo**, como el de la
  credencial (`qr.codigo_efimero`), pero firmado sobre un valor distinto
  (`"afiliar:" + token`): el QR de la credencial no sirve para afiliar ni al
  revés. Lo pueden escanear varias personas dentro de la ventana (una
  asamblea). Al escanearlo, la persona recibe un pase de 60 minutos para
  terminar el proceso; el enlace del QR no queda en la barra del navegador.
- **A10. Tres frenos al gasto** (cada verificación cuesta: identidad + lectura
  del recibo): tope por delegado y por día (`Sindicato.afiliacion_tope_diario`,
  20 por defecto, contado en la base), el tope por CUIL y hora que ya existe
  (`identidad.tope_intentos`) y el freno por IP de los ingresos. Sin captcha.
- **A11. Datos que se piden**: los de hoy (CUIL, DNI, nombre, apellido, fecha
  de nacimiento, género) más **mail** (confirmado con un código de 6 dígitos si
  el canal de mail está prendido), **provincia y localidad** (obligatorias, la
  misma regla del padrón) y teléfono (opcional).
- **A12. Antigüedad máxima del recibo configurable por sindicato**
  (`Sindicato.afiliacion_meses_recibo`, 6 por defecto). La herramienta de
  prueba sigue con su tope propio.
- **A13. No se gasta de más**: quien ya está activo en el padrón del sindicato
  recibe «Ya estás afiliado/a»; quien tiene una solicitud pendiente, «Tu
  solicitud está en revisión». Ninguno de los dos llega a las verificaciones.
- **A14. Qué se guarda de un rechazo automático**: nada de la persona. Solo el
  intento (sindicato, delegado, cuándo, resultado, llamadas pagas) en
  `AfiliacionIntento`, que es además el contador del tope diario y la base para
  decidir quién paga las verificaciones.
- **A15. Aceptar** (una transacción): crea o reactiva el empadronamiento
  (`Trabajador`, seccional del delegado, que quien acepta puede cambiar dentro
  de su alcance; `fecha_afiliacion` = hoy), crea la cuenta de la persona con sus
  datos (`db.asegurar_cuenta`, `db.guardar_datos_personales`; el mail confirmado
  queda como mail del padrón), borra las fotos y manda el mail con el enlace
  para elegir la clave (token firmado, 7 días; se puede reenviar desde la
  bandeja). Al elegir la clave la cuenta queda en **nivel 4** con origen nuevo
  `afiliacion_online` (identidad verificada y aceptada por el sindicato).
  Si la persona **ya tiene cuenta** por otro sindicato, no se le tocan los datos
  ni la clave: el mail le dice que entra con su clave de siempre.
- **A16. Rechazar**: motivo obligatorio (interno, no viaja a la persona), mail
  neutro («no pudimos aceptar tu solicitud, acercate al sindicato») y fotos
  borradas.
- **A17. El disclaimer se configura por sindicato**: el porcentaje
  (`Sindicato.afiliacion_cuota_pct`) y el texto (`Sindicato.afiliacion_disclaimer`,
  con `{porcentaje}` y `{sindicato}`; vacío = el de muestra de `afiliacion.py`).
  **Sin porcentaje cargado no se genera el QR**: el texto no puede decir «X %».
  En la solicitud queda el texto exacto que la persona aceptó, el porcentaje y
  la fecha y hora. El texto de muestra suma una línea de consentimiento para el
  tratamiento de los datos (Ley 25.326), también a revisar por Legales.
- **A18. El delegado ve lo que generó**: en su pestaña, debajo del QR, la lista
  de sus solicitudes con primer nombre, inicial del apellido, fecha y estado
  (enviada / aceptada / rechazada). Sin CUIL, DNI ni mail.
- **A19. Permiso propio**: sección `afiliaciones` (grupo Padrón, módulo
  `afiliacion_online`). El recorte por seccional va en la consulta (la del
  delegado al momento de la solicitud). La configuración (porcentaje, texto,
  meses, tope) es solo del Super Admin.
- **A20. Cada vez que alguien abre las fotos queda registrado** (quién y
  cuándo, en la solicitud).
- **A21. La herramienta de `/entornos` queda como está**: prueba sin guardar
  nada. La página pública nueva usa la misma pantalla con sus pasos de más.
- **A22. El módulo existe en todos los entornos** (también en la Demo). Sin
  `DIDIT_API_KEY` no se genera el QR y la pestaña dice por qué; con una clave de
  prueba (`sk_test_`) todo corre simulado.

## Recorrido

1. **Delegado** (`/app`, pestaña «Afiliar», solo con módulo y tilde): ve el QR
   con su cuenta regresiva y la lista de sus solicitudes.
2. **Persona** escanea → `GET /afiliarme/{token}?k=…` valida el código, deja el
   pase y redirige a `/afiliarme`. Pasos: datos (con mail y su código) → DNI
   frente y dorso → selfie → recibo → verificación → disclaimer y firma →
   «Recibimos tu solicitud. Te avisamos por mail a …».
3. **Verificación** (igual que hoy, barato → caro, corta al primer rechazo):
   datos locales → recibo (mismo extractor y enmascarado de `/api/leer`) →
   identidad (`identidad.correr`). Rechazado: no sigue. Aprobable o «para
   revisar»: firma y queda **pendiente**.
4. **Sindicato** (`/admin`, pestaña «Afiliaciones»): bandeja con filtros por
   estado, detalle con datos, resultado paso a paso y fotos, Aceptar / Rechazar.
5. **Persona aceptada**: mail con enlace → `/afiliarme/clave` → elige clave →
   entra a la app.

## Modelo de datos

- `Trabajador.es_delegado: bool = False`.
- `Sindicato`: `afiliacion_cuota_pct: float = 0`, `afiliacion_disclaimer: str = ""`,
  `afiliacion_meses_recibo: int = 6`, `afiliacion_tope_diario: int = 20`.
- `SolicitudAfiliacion`: sindicato, seccional, delegado (id de `Trabajador` y
  CUIL), datos declarados (cuil, dni, nombre, apellido, nacimiento, género,
  mail, mail confirmado, teléfono, provincia, localidad), `estado`
  (`verificada` = pasó la verificación y falta firmar · `pendiente` ·
  `aceptada` · `rechazada`), `resultado` (`aprobable` · `revisar`), `fases`
  (JSONB, el resultado paso a paso), `recibo` (JSONB: período, empleador, CUIT
  del empleador, meses), `firma` (bytes), `disclaimer_texto`, `cuota_pct`,
  `aceptado_en`, `creada`, `resuelta_en`, `resuelta_por`, `motivo`,
  `trabajador_id` (al aceptar), `vistas` (JSONB).
- `SolicitudAfiliacionImagen`: solicitud, tipo (`dni_frente`, `dni_dorso`,
  `selfie`, `recibo`), bytes, mime, creada. Las imágenes pasan por
  `imagenes.achicar` (perfil `adjunto`); un PDF queda como llegó.
- `AfiliacionIntento`: sindicato, delegado, cuándo, resultado, llamadas pagas.
  Sin datos de la persona.
- Limpieza perezosa (al listar la bandeja y al crear una solicitud): fotos de
  una pendiente con más de 30 días; solicitudes `verificada` sin firmar con
  más de 24 horas, enteras.
- Columnas JSON con `db.JSON_TIPO`; bytes diferidos como el resto. Las columnas
  con CUIL entran al `INVENTARIO` de `regularizar_cuit.py`.

## Rutas

```
Delegado (sesión de trabajador + módulo + es_delegado; si no, 403)
GET  /api/app/afiliar/estado        habilitado, motivo si no, qr (svg), vence_en
GET  /api/app/afiliar/qr            renueva el QR
GET  /api/app/afiliar/solicitudes   las que originó (A18)

Persona (pública; pase firmado de 60 min en la cookie pase_afiliacion)
GET  /afiliarme/{token}?k=          valida el QR, deja el pase, redirige
GET  /afiliarme                     la pantalla (sin pase: «pedile el QR a tu delegado»)
GET  /api/afiliarme/estado          sindicato, pasos, meses del recibo, disclaimer, canal de mail
POST /api/afiliarme/mail/codigo     manda el código al mail declarado
POST /api/afiliarme/mail/confirmar  verifica el código
POST /api/afiliarme/verificar       corre las verificaciones; deja la solicitud «verificada»
POST /api/afiliarme/firmar          firma + disclaimer aceptado → «pendiente»
GET  /afiliarme/clave?t=            elegir la clave (enlace del mail)
POST /afiliarme/clave

Sindicato (/admin, sección afiliaciones)
GET  /admin/afiliaciones/lista            paginada, filtros estado y texto, alcance en la consulta
GET  /admin/afiliaciones/{id}             detalle
GET  /admin/afiliaciones/{id}/imagen/{tipo}   solo pendiente; registra la vista
POST /admin/afiliaciones/{id}/aceptar     {seccional_id?}
POST /admin/afiliaciones/{id}/rechazar    {motivo}
POST /admin/afiliaciones/{id}/reenviar    reenvía el mail de aceptación
GET  /admin/afiliaciones/configuracion    (Super Admin)
POST /admin/afiliaciones/configuracion    (Super Admin)
POST /admin/trabajador/delegado           {trabajador_id, es_delegado}
```

Un id de otro sindicato o fuera del alcance es **404**. Errores con código
propio `E-AFIL-…` en `errores.py`.

## Seguridad

- **Rutas nuevas y su guardián**: las del delegado, sesión de trabajador +
  módulo + tilde; las de la persona, el pase firmado (propósito propio, 60
  min) que solo se obtiene con un QR vigente de un delegado activo de un
  sindicato con el módulo; las del panel, `PERMISOS_RUTAS` (sección
  `afiliaciones`) y alcance de seccional en la consulta.
- **Datos que toca**: los más sensibles del sistema. Afiliación sindical (dato
  sensible por ley), imagen del DNI y de la cara. Por eso A5 (borrado al
  resolver), A20 (registro de vistas), bytes diferidos y servidos solo como
  descarga autenticada. La respuesta de `/verificar` sigue sin llevar CUIL,
  nombre ni DNI.
- **Terceros**: Didit (identidad) y Anthropic (lectura del recibo, con el
  enmascarado de siempre), los dos ya usados por la herramienta. Resend para
  los mails.
- **Secretos**: ninguno nuevo. `DIDIT_API_KEY` pasa a usarse fuera de
  `/entornos`.
- **Abuso**: una página pública que dispara llamadas pagas. La frenan el QR
  efímero (hay que tener a un delegado delante), los tres topes de A10 y que el
  pase no se puede fabricar. Un rechazo no dice qué dato falló más allá de lo
  que hoy dice la herramienta.
- **Suplantación**: el CUIL del recibo y el del DNI tienen que ser el declarado
  (regla que ya existe). El mail se confirma por código antes de verificar; el
  enlace de la clave llega solo a ese mail y vence.
- **Activo afectado** (relevamiento XSK): identidad del trabajador y padrón.

## Qué NO se hace ahora

- Afiliación sin delegado (un enlace público del sindicato).
- Que el delegado firme o intervenga en la pantalla de la persona.
- Notificar al empleador o generar el formulario de descuento de cuota.
- Decidir quién paga las verificaciones (queda medido en `AfiliacionIntento`).

## Bloques

1. Modelo, migración, motor (`afiliacion.py`), rutas y tests de servidor.
   Contrato en `docs/afiliacion/API.md`.
2. Pantallas: pestaña «Afiliar» del delegado (dos modelos de diseño), página
   pública, «elegí tu clave», pestaña «Afiliaciones» del panel y el tilde de
   delegado en Trabajadores.
3. QA independiente (servidor y pantalla) y correcciones.

## Ajustes del QA (2026-12-03, no cambian las decisiones)

Lo que el QA independiente de servidor obligó a precisar. Las decisiones A1 a
A22 quedan como están; esto dice cómo se leen.

- **A8, «activo y registrado»**: se lee «activo y con cuenta con clave». No se
  usa `Trabajador.registrado`, que en el proyecto significa «la persona ya
  estaba en este padrón cuando creó su cuenta» (`db.padron_responde_por`) y
  dejaba afuera al delegado que se afilió primero por otro sindicato.
- **A10, los topes cuentan antes de gastar**: el intento por CUIL y hora se
  anota antes de la primera llamada paga, y la lectura del recibo cuenta como
  gasto desde que sale, también si falla.
- **A11, lo que entra se limpia antes de usarse**: los textos pierden los
  caracteres de control, el domicilio tiene tope de largo y cada archivo se
  reconoce por su contenido (imagen o PDF; la selfie, solo imagen) antes de
  cualquier verificación.
- **A15, quién ya tiene cuenta**: «ya tiene cuenta» es «ya tiene cuenta con
  clave». Una fila de persona sin clave (creada por el padrón de otro
  sindicato) recibe los datos de la solicitud, como en cualquier alta de padrón.
- **A17, sin cuota no se firma**: si el sindicato deja de estar listo (borra la
  cuota) entre la verificación y la firma, la firma se rechaza (`E-AFIL-12`).
- **A5, los 30 días**: la limpieza de fotos corre al arrancar la app y cada vez
  que un delegado abre su pestaña, además de al abrir la bandeja.
- **Borrar una seccional** deja sus solicitudes sin seccional (las ve quien
  tiene alcance general).
- **Del QA de pantallas**: aceptar una solicitud pide una confirmación dentro del
  modal; los datos del primer paso se validan antes de sacar las fotos
  (`POST /api/afiliarme/datos`, misma función que la verificación, sin gastar ni
  guardar); el texto de aceptación propio tiene que incluir `{porcentaje}`;
  nombre, apellido, teléfono y mail tienen tope de largo y lo que se pasa se
  rechaza; y **edad mínima de 16 años** (art. 13 de la Ley 23.551, a confirmar
  por Legales junto con el texto).

## Ajuste de SDN (2026-12-03, después del merge)

- **A8, la marca de delegado no depende del módulo**: «Marcar como delegado» y
  la etiqueta «delegado» de Trabajadores se ofrecen y se ven siempre, con
  `afiliacion_online` prendido o apagado, y `POST /admin/trabajador/delegado`
  no pide el módulo. Ser delegado es un dato de la persona en el gremio. Lo que
  sigue pidiendo el módulo es la pestaña «Afiliar» de su app, el QR y la
  bandeja «Afiliaciones».
- **A7 / A17, el texto propio tiene que decir la cuota, no llevar un marcador**:
  vale con `{porcentaje}` o escribiendo el mismo porcentaje que se guarda en
  ese pedido («2 %», «2,5%», «2.5 por ciento»); otro número no vale, así el
  texto no puede quedar diciendo una cuota vieja (`afiliacion.dice_la_cuota`).
  La configuración suma «Partir del texto de muestra», que lleva la muestra al
  campo con sus marcadores.
