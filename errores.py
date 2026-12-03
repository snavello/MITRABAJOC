"""Códigos de error propios de Mi Trabajo.

Por qué existe este archivo (2026-08-26): un recibo fallaba al verificarse y
la pantalla decía "No pudimos verificar este recibo. Probá con una foto más
nítida o el PDF." Ese texto era el `detail` del handler global de
excepciones, o sea el mismo mensaje para CUALQUIER error de CUALQUIER ruta.
Mandaba a sacar la foto de nuevo por una fórmula mal cargada, y sobre todo
hacía imposible saber qué pasó sin ir a leer el log del servidor.

La regla, entonces:

- **Cada error que ve una persona lleva un código.** El código dice
  exactamente qué falló; el texto explica qué hacer. Si alguien reporta
  "me sale E-RECIBO-02" ya sabemos dónde mirar, sin pedirle capturas.
- **El mensaje de "probá con otra foto" es SOLO de los dos errores reales de
  lectura** (E-RECIBO-01 y E-RECIBO-02). Ningún otro error puede sugerir eso.
- **E-INTERNO-00 es el único que no sabemos qué es**: es la red de seguridad
  para una excepción no prevista. Por eso, y solo ese, además del código
  lleva una referencia corta (`ref`) que se imprime junto al traceback en el
  log del servidor: con ese `ref` se encuentra el error exacto en Render sin
  tener que adivinar el horario.

Para agregar un código nuevo: sumarlo a MENSAJES con un texto que le sirva a
quien lo lee (qué pasó y qué puede hacer), y lanzarlo con
`raise ErrorApp("E-...")`. El código viaja al frontend en el JSON, junto al
mensaje, y se muestra en chiquito debajo.
"""
from fastapi import HTTPException

# código -> (status HTTP, mensaje para la persona)
MENSAJES = {
    # --- Lectura del recibo (los ÚNICOS que hablan de la foto) -------------
    "E-RECIBO-01": (422, "No pudimos leer el recibo. Probá con una foto más nítida "
                         "o subí el PDF original."),
    "E-RECIBO-02": (422, "La imagen no es lo bastante clara para leerla con seguridad. "
                         "Sacá la foto de nuevo con buena luz, o subí el PDF."),

    # Una imagen con más píxeles de los que se pueden abrir (se mira en la
    # cabecera, sin decodificarla). No es un error de lectura y no dice "foto":
    # lo que hay que cambiar es el tamaño, y el PDF es la salida.
    "E-IMAGEN-01": (400, "La imagen es demasiado grande para procesarla. Usá una de menor "
                         "resolución, o subí el PDF del documento."),

    # El archivo no es una foto JPG, PNG o WEBP ni un PDF (se decide por su
    # contenido). No dice "probá con otra foto": el problema es el formato.
    "E-IMAGEN-02": (400, "Ese archivo no es una imagen JPG, PNG o WEBP ni un PDF. "
                         "Subilo en uno de esos formatos."),

    # --- Verificación del recibo ------------------------------------------
    "E-RECIBO-03": (500, "No pudimos terminar de verificar este recibo. El recibo se "
                         "leyó bien: el problema está de nuestro lado."),
    # El recibo se leyó bien: el problema es de quién es. No habla de la foto
    # (la foto está perfecta) y no repite el CUIL ajeno, que es dato de otra
    # persona -- lo único que hace falta decir es que ese recibo no es suyo.
    "E-RECIBO-04": (403, "Este recibo no está a tu nombre: el CUIL que figura no es el "
                         "tuyo. Solo podés verificar tus propios recibos. Si es tuyo y "
                         "el CUIL del recibo está mal impreso, avisale a tu sindicato."),

    # --- Comprobante de aportes de ARCA (semáforo) ------------------------
    "E-APORTE-01": (422, "No pudimos leer el comprobante. Probá con una captura más "
                         "nítida o con el PDF que descargaste de ARCA."),
    "E-APORTE-02": (422, "El archivo no parece un comprobante de aportes de ARCA. "
                         "Revisá que hayas subido la pantalla correcta."),
    # Mismo criterio que E-RECIBO-04, para el otro documento que sube el
    # trabajador: el comprobante se leyó bien, no es suyo.
    "E-APORTE-03": (403, "Este comprobante no está a tu nombre: el CUIL que figura no es "
                         "el tuyo. Entrá a ARCA con tu propia clave fiscal y subí tu "
                         "comprobante."),

    # --- Sesión / identidad ------------------------------------------------
    "E-SESION-01": (400, "No pudimos determinar tu sindicato. Volvé a ingresar."),
    "E-SESION-02": (400, "No pudimos determinar tu identidad. Volvé a ingresar."),

    # --- CUIL / CUIT con dígito verificador (PLAN_CUIT_MOD11.md) ---------
    # Se exigen donde un número NACE (altas, registro, carga masiva); donde se
    # referencia uno que ya existe (logins, filtros) no se mira el verificador.
    # No hablan de la foto: no es un error de lectura, es un número mal escrito.
    "E-IDENT-01": (422, "El CUIL no es válido: revisá los 11 números. Si es el que "
                        "figura en tu recibo de sueldo, avisale a tu sindicato."),
    "E-IDENT-02": (422, "El CUIT no es válido: revisá los 11 números."),
    # El número ya existe y alguien intenta cambiarlo desde una edición. No se
    # puede: une a la persona con su cuenta, sus recibos y sus trámites, y
    # cambiarlo en una sola tabla corta todo eso en silencio.
    "E-IDENT-03": (409, "El CUIL/CUIT no se cambia desde una edición: es la identidad "
                        "de la persona en todo el sistema. Si está mal, pedile a la "
                        "plataforma que lo corrija."),
    # --- Registro y recuperación de cuenta (PLAN_REGISTRO.md) ---------------
    # Ninguno habla de la foto: son errores de la persona o del canal de mail.
    "E-REGISTRO-01": (400, "No pudimos comprobar que sos una persona. Probá de nuevo."),
    "E-REGISTRO-02": (400, "El código es incorrecto o ya venció. Pedí uno nuevo."),
    "E-REGISTRO-03": (429, "Ya pediste varios códigos. Esperá una hora para pedir otro."),
    "E-REGISTRO-04": (403, "Tu sindicato pide confirmar con el mail que ellos tienen cargado, "
                           "y todavía no hay uno. Pedile al sindicato que lo cargue."),
    "E-REGISTRO-05": (429, "Hiciste demasiados intentos desde este lugar. "
                           "Esperá un minuto y probá de nuevo."),
    "E-REGISTRO-06": (503, "No pudimos mandar el mail en este momento. "
                           "Probá de nuevo en unos minutos."),
    # --- Asistente del Panel Sindical (docs/ASISTENTE_PANEL.md) -----------
    "E-ASISTENTE-01": (502, "El asistente no pudo responder en este momento. Los filtros "
                            "del panel siguen funcionando a mano; probá de nuevo en un rato."),

    # --- Encuestas (SPRINT_ENCUESTAS.md) ----------------------------------
    # El motivo real lo agrega quien lo lanza (ya respondiste, no estás en el
    # padrón, la encuesta cerró, falta una pregunta): son cosas distintas
    # para la persona y todas terminan en "tu respuesta no se guardó".
    "E-ENCUESTA-01": (400, "No se pudo enviar tu respuesta."),
    # La exportación tiene su propio código porque su motivo más común no es
    # un error: es el umbral frenando un grupo demasiado chico, y quien lo
    # pide tiene que entender que el archivo no existe, no que falló algo.
    "E-ENCUESTA-02": (400, "No se pudo exportar esta encuesta."),

    # --- Servidor saturado (503, no es un error del recibo ni de la persona) -
    "E-SERVIDOR-01": (503, "El servidor está ocupado y no pudo atender el pedido. "
                           "Esperá unos segundos y probá de nuevo."),
    "E-SERVIDOR-03": (503, "El panel está ocupado, reintentá en unos segundos."),
    # Cupo de lecturas simultáneas (main._preparar_con_cupo): se esperó el turno
    # y no llegó. No dice "foto": no es un error de lectura.
    "E-SERVIDOR-04": (503, "Estamos leyendo muchos documentos a la vez y no hubo lugar a "
                           "tiempo. Esperá un minuto y probá de nuevo."),
    "E-SERVIDOR-02": (503, "La consulta tardó más de lo permitido y se cortó. "
                           "Probá de nuevo con un rango de fechas más corto o menos "
                           "filtros; si sigue pasando, avisá a tu sindicato."),

    # --- Fiesta de Fin de Año: entradas (PLAN_FIESTA.md) --------------------
    # Ninguno habla de la foto. El 01 no dice cuál de los dos datos está mal.
    "E-FIESTA-01": (401, "El legajo o el DNI no coinciden con el padrón del sindicato. "
                         "Revisalos; si siguen sin entrar, consultá en tu sindicato."),
    "E-FIESTA-02": (409, "No quedan tantas entradas disponibles."),
    "E-FIESTA-03": (409, "Con esa cantidad pasás el máximo de entradas por afiliado."),
    "E-FIESTA-04": (502, "MercadoPago no respondió y no se reservó nada. Probá de nuevo."),
    "E-FIESTA-05": (503, "El cobro no está configurado todavía. Avisale al sindicato."),
    "E-FIESTA-06": (403, "La entrada todavía no está habilitada."),
    "E-FIESTA-07": (403, "El código del QR venció: que la persona renueve la pantalla."),
    "E-FIESTA-08": (409, "Ya ingresaron todas las personas de esta entrada."),
    "E-FIESTA-09": (409, "Esta reserva no está pagada: no habilita el ingreso."),
    "E-FIESTA-10": (401, "Usuario o clave incorrectos."),
    "E-FIESTA-11": (422, "Hay una fila del padrón con datos inválidos."),

    # --- Afiliación en línea por delegado (PLAN_AFILIACION_ONLINE.md) ---------
    "E-AFIL-01": (403, "Este enlace no es válido o venció. Pedile al delegado que te "
                       "muestre su código de nuevo."),
    "E-AFIL-02": (409, "Ya estás afiliado o afiliada a este sindicato."),
    "E-AFIL-03": (409, "Ya tenés una solicitud de afiliación enviada, esperando que el "
                       "sindicato la revise."),
    "E-AFIL-04": (429, "Hoy ya se hicieron todas las verificaciones que permite este "
                       "delegado. Probá mañana."),
    "E-AFIL-05": (422, "No pudimos verificar tu identidad con lo que enviaste, así que no "
                       "podemos seguir con la afiliación por este medio. Consultá en tu "
                       "sindicato."),
    "E-AFIL-06": (409, "Esta verificación ya no está disponible. Volvé a empezar."),
    "E-AFIL-07": (422, "El código no es correcto o venció."),
    "E-AFIL-08": (422, "Revisá los datos: hay alguno incompleto o con un formato inválido."),
    "E-AFIL-09": (409, "Esta solicitud ya fue resuelta."),
    "E-AFIL-10": (422, "La seccional elegida no es válida o está fuera de tu alcance."),
    "E-AFIL-11": (410, "Este enlace ya se usó o venció."),
    "E-AFIL-12": (409, "El sindicato todavía no dejó lista la afiliación en línea."),
    "E-AFIL-13": (422, "Confirmá tu mail con el código que te enviamos."),
    "E-AFIL-14": (422, "La clave tiene que tener al menos 8 caracteres."),
    "E-AFIL-15": (429, "Demasiados intentos. Esperá unos minutos y probá de nuevo."),

    # --- Eventos: el módulo que generaliza la Fiesta (PLAN_EVENTOS.md) -------
    # El cobro apagado, el legajo/DNI y el cupo reusan los E-FIESTA-*: el texto
    # ya sirve tal cual. Estos son los que el módulo suma.
    "E-EVENTO-01": (409, "Este evento no está abierto a reservas."),
    "E-EVENTO-02": (503, "No se pueden guardar credenciales de cobro en este entorno: falta la "
                         "clave de cifrado del servidor. Los eventos gratuitos funcionan igual."),
    "E-EVENTO-03": (400, "Ese cambio de estado no se puede hacer."),
    "E-EVENTO-04": (409, "Esta entrada fue anulada y no permite el ingreso."),
    "E-EVENTO-05": (409, "Esta reserva venció sin pagarse: no habilita el ingreso."),

    # --- Red de seguridad --------------------------------------------------
    "E-INTERNO-00": (500, "Se produjo un error inesperado y no pudimos completar la "
                          "operación. Probá de nuevo en un momento; si vuelve a "
                          "pasar, pasale este código a tu sindicato."),
}


# Ruta -> código con el que se reporta una excepción NO prevista ocurrida ahí.
# Sirve para que la pantalla diga algo cierto en vez del genérico: si falla
# /api/validar, el recibo YA se leyó bien (eso pasó en /api/leer, antes), así
# que mandar a sacar otra foto es mentira. Lo que no esté acá cae en
# E-INTERNO-00, que no promete saber qué pasó.
CODIGO_POR_RUTA = {
    "/api/validar": "E-RECIBO-03",
}


def codigo_de_ruta(path: str) -> str:
    return CODIGO_POR_RUTA.get(path, "E-INTERNO-00")


class ErrorApp(HTTPException):
    """Un error con código propio. El status y el mensaje salen de MENSAJES,
    así que el mismo error dice siempre lo mismo, se lance desde donde se
    lance. `detalle_extra` agrega contexto al final, cuando hace falta."""

    def __init__(self, codigo: str, detalle_extra: str = ""):
        status, mensaje = MENSAJES[codigo]
        super().__init__(status, f"{mensaje} {detalle_extra}".strip())
        self.codigo = codigo


def cuerpo(codigo: str, detalle: str = None) -> dict:
    """El JSON que recibe el frontend: mensaje + código, siempre igual."""
    return {"detail": detalle or MENSAJES[codigo][1], "codigo": codigo}
