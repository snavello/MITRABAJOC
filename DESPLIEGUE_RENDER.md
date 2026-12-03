# Desplegar Mi Trabajo en Render — dos servicios: Pruebas y Demo

Desde 2026-09 la app corre en **dos servicios web de Render con su propio
Postgres cada uno**, según [`PLAN_ENTORNOS.md`](PLAN_ENTORNOS.md):

| Servicio | Rama que sigue | Base | Para qué |
|----------|----------------|------|----------|
| `mitrabajo-demo` (el original, misma URL de siempre) | `demo` | `mitrabajo-db` (la original) | Versión estable para mostrar. Solo cambia cuando alguien la promueve. |
| `mitrabajo-pruebas` | `main` | `mitrabajo-pruebas-db` | Lo último de `main`, redeploy con cada push. Datos sintéticos, descartables. |

Las dos comparten la misma configuración salvo la rama, la base, los
secretos y la variable `ENTORNO`. **El esquema lo administra Alembic y
corre solo en cada deploy** (Pre-Deploy Command), ya no a mano.

## Requisitos previos
- El repositorio en GitHub, con las ramas `main` y `demo`.
- Cuenta en render.com con la GitHub App de Render autorizada sobre el repo.
- Claves de la API de Anthropic: una por entorno (Workspaces "Demo" y
  "Pruebas" en console.anthropic.com, con tope de gasto cada una).

## Configuración común a los dos servicios web
- Runtime: Python 3
- Build Command: `pip install -r requirements.txt`
- **Pre-Deploy Command: `python -m alembic upgrade head`** — corre después
  del build y antes de que la instancia nueva reciba tráfico. Si la
  migración falla, el deploy se cancela y sigue sirviendo la versión
  anterior. (Se usa `python -m alembic` y no `alembic` porque en la Shell
  de Render el ejecutable no siempre está en el PATH.)
- Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
  - **Mejora de seguridad pendiente (XSK H-0006)**: agregar
    `--proxy-headers --forwarded-allow-ips="*"` para que la app vea el
    esquema real (`https`) y la IP real detrás del proxy de Render. Hoy sin
    esto el esquema llega como `http`, así que el flag `Secure` de las
    cookies se decide por entorno (solo demo/prod, ver `main.COOKIE_SECURE`).
    Con el flag, se puede pasar a decidir `Secure` por `request.url.scheme`
    y cubrir también Pruebas.
- **Health Check Path: `/healthz`** (Settings → Health & Alerts). Es la
  pregunta "¿el proceso está vivo?": responde 200 sin tocar la base y sin
  usar el threadpool, así contesta aun con la app saturada. Hasta el
  2026-09-19 no había ninguno configurado. **No apuntarlo a `/readyz`**: esa
  ruta sí consulta la base (`SELECT 1`, techo de 2 s) y sirve para mirar a mano
  o desde un monitor externo; si Render la usara, una base lenta reiniciaría el
  web service, que no arregla nada y corta a los que sí estaban siendo
  atendidos.
- Auto-Deploy: encendido (cada servicio sobre SU rama).

## Variables de entorno

| Variable | Demo | Pruebas | Notas |
|----------|------|---------|-------|
| `DATABASE_URL` | Internal URL de `mitrabajo-db` | Internal URL de `mitrabajo-pruebas-db` | Si está, la app usa Postgres. |
| `ENTORNO` | `demo` | `pruebas` | En `pruebas` la app muestra un distintivo fijo con entorno y versión; en `demo` no muestra nada. Sin la variable tampoco muestra nada. Ver `entorno.py`. |
| `URL_PUBLICA` | `https://demo.micolmena.com.ar` | `https://pruebas.micolmena.com.ar` | El origen público del entorno: con él se arman el retorno de Google, los enlaces de los avisos y los QR. Sin la variable vale el de `entorno.URLS`. |
| `HOSTS_PERMITIDOS` | — | — | Opcional: nombres de host extra que la app acepta, separados por coma. Los del dominio propio y las dos direcciones de Render ya están en `entorno.hosts_permitidos()`. |
| `REENVIO_HOST_ANTERIOR` | no se carga | no se carga | Un pedido que llega por la dirección de Render del servicio (`mitrabajo.onrender.com`, `mitrabajo-pruebas.onrender.com`) se reenvía con un 308 a la misma ruta en `URL_PUBLICA` (`entorno.reenvio_de_host`); `/healthz` y `/readyz` se atienden donde llegan. Poner `0` lo apaga sin tocar código. |
| `COOKIES_HTTP_EN_PRUEBAS` | no se carga | no se carga | Solo del arnés de tests (`conftest.py`, que habla HTTP): apaga la marca `Secure` de las cookies y el HSTS en `pruebas`. **No se carga en Render**; en `demo` y `prod` se ignora siempre. |
| `ANTHROPIC_API_KEY` | clave del Workspace "Demo" | clave del Workspace "Pruebas" | Nunca la misma en los dos. |
| `PLATAFORMA_CUIT` | `20000000000` | `20000000000` | |
| `PLATAFORMA_PASSWORD` | propia | **distinta** de la de demo | |
| `SESSION_SECRET` | propio | **distinto** | Cambiarlo desloguea a todos los usuarios de ese entorno. |
| `PYTHON_VERSION` | `3.12.8` | `3.12.8` | Redundante con `.python-version` a propósito: evita que Render tome 3.14, que rompe SQLModel. |
| `GRAFANA_URL` / `GRAFANA_TOKEN_LECTURA` / `GRAFANA_TOKEN_CONFIG` | — | URL del stack de Grafana Cloud y dos tokens de cuenta de servicio | Solo Pruebas por ahora. Los usa la pestaña Observabilidad de `/entornos` (`observabilidad/panel.py`). `_LECTURA` es rol **Viewer** (lee estado y configuración); `_CONFIG` es rol **Editor** (cambia el mail y el intervalo de aviso), nunca Admin. Vencen al año: renovarlos en Grafana (Administration → Service accounts) y actualizar la variable. Sin ellas la pestaña dice qué falta. |
| `GRAFANA_METRICS_TOKEN` | — | Token de Grafana Cloud con permiso `metrics:write` y nada más | Solo Pruebas. Lo usa el hilo de la app que junta las métricas de Render y las escribe en Grafana (`observabilidad/hilo_colector.py`): es la segunda vía del colector, respaldo de GitHub Actions. Usa además `RENDER_API_KEY` (que ya está para la pestaña Planes). Sin alguna de las dos, o con `COLECTOR_METRICAS=off`, no arranca. |
| `SENTRY_DSN` | — | DSN del proyecto de Sentry (`colm3na-pruebas`) | Sin ella Sentry no hace nada. El DSN solo permite ENVIAR eventos, no leerlos; aun así va como variable y no en el repo. Ver `sentry_config.py`. |
| `TELEGRAM_BOT_TOKEN` | — | Token del bot `Colm3na_bot` (BotFather) | Avisos al teléfono (`telegram.py`): errores al instante, resumen diario, alertas de Grafana. Rotar en BotFather con Revoke y actualizar acá. |
| `TELEGRAM_CHAT_ID` | — | Id numérico del chat del equipo | Adónde van los avisos. No es secreto. Con `TELEGRAM_RESUMEN_HORA` (HH:MM, opcional, 21:00 por defecto) se cambia la hora del resumen. |
| `SENTRY_AUTH_TOKEN` | — | Token personal de Sentry, solo lectura (Project, Issue & Event y Organization: Read) | Lo usa la pestaña Observabilidad para MOSTRAR los errores (`observabilidad/sentry_panel.py`). Sin él se siguen enviando errores pero la pestaña dice "falta el token". No vence: revocarlo si se deja de usar. Reemplaza a la vieja `SENTRY_URL`, que ya no se lee. |
| `VAPID_PRIVATE_KEY` / `VAPID_PUBLIC_KEY` / `VAPID_CLAIM_EMAIL` | propias | propias (o ninguna: el push queda apagado) | Las suscripciones push son por origen; no se comparten entre URLs. |
| `ESCALAS_AUTO` | — | `1` para prender el proceso diario que actualiza la grilla salarial | Solo corre en `pruebas` (en otro entorno el hilo no arranca aunque esté en 1). Sin la variable, apagado; el botón «Buscar ahora» de la vista de estado (`/entornos/herramientas/convenio-escalas/estado`) anda igual. Para LEER el PDF necesita `ANTHROPIC_API_KEY` y `MOCK_EXTRACTOR` en `0` (con el mock, la lectura no corre y la vista lo dice); para avisar necesita `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (sin ellos el proceso anda pero no avisa). Cada mes gasta ocho llamadas de IA (dos lecturas de cuatro). Ver `escalas_proceso.py`. |
| `ESCALAS_HORAS` | — | Pasadas del proceso, `HH:MM` separadas por coma, hora de Buenos Aires | Opcional; default `10:00,16:00`. Una hora mal escrita se ignora; si ninguna sirve, vale el default. |
| `RESEND_API_KEY` | clave del equipo "Demo" de Resend | clave del equipo "Pruebas" | Canal de mail del registro y la recuperación de clave (`correo.py`, PLAN_REGISTRO.md). Sin ella y sin `MAIL_REMITENTE` el canal queda apagado en silencio: el registro cae a nivel 1 visible y la recuperación deriva al sindicato (D9). Rotar en Resend → API Keys. |
| `MAIL_REMITENTE` | `Colm3na <no-responder@avisos.colm3na.com.ar>` | ídem | Remitente de los códigos. El subdominio `avisos.colm3na.com.ar` tiene que estar verificado en Resend (DKIM/SPF en Cloudflare); el dominio raíz queda para el mail humano (Google Workspace). No es secreto. |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET` | sitio Turnstile "demo" | sitio Turnstile "pruebas" | Captcha de Cloudflare en los dos registros y en la recuperación (`captcha.py`). Sin las dos, apagado en silencio. La `SITE_KEY` se imprime en el HTML (no es secreta); el `SECRET` no sale nunca. Cambiarlas exige reiniciar el servicio: la CSP y el widget se fijan al arrancar. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | cliente OAuth "Demo" de Google Cloud | cliente OAuth "Pruebas" | «Continuar con Google» en `/ingresar`, `/ingresar-empresa` y `/admin` (`google_auth.py`). Sin las dos, apagado en silencio: el botón no se dibuja y las rutas dan 404. Un cliente por entorno (cada uno con su URI de retorno). El `SECRET` no sale nunca. Pasos en «Ingreso con Google» más abajo. |
| `DASHSCOPE_API_KEY` | — | clave de Alibaba Cloud Model Studio (región Singapur) | Solo para el **Laboratorio de modelos** de `/entornos` → Herramientas (`laboratorio_modelos.py`, ficha `docs/LABORATORIO_MODELOS.md`): lee recibos con Qwen 3.8 para compararlo con Claude. No la usa ninguna ruta de la app. Sin ella, los modelos de Qwen se ven pero no se pueden elegir. Opcional `DASHSCOPE_BASE_URL` con el host del Workspace (si no, el host legado `dashscope-intl`). |
| `MOONSHOT_API_KEY` | — | clave de platform.kimi.ai (plataforma internacional) | Ídem, para Kimi K3 / K3.1 Pro. Opcional `MOONSHOT_BASE_URL`. Las lecturas de estos proveedores NO van a Uso de IA de `/plataforma` (eso es el consumo de Anthropic): quedan en los ensayos del laboratorio. |
| `OPENAI_API_KEY` | — | clave de platform.openai.com (prepago, mínimo US$ 5) | Ídem, para GPT-6.1 Sol / Terra y GPT-6 Luna / Astra. Opcional `OPENAI_BASE_URL`. Las tres claves se pueden pegar también desde la pantalla del laboratorio (quedan en `ConfiguracionPlataforma.claves_laboratorio`); la variable de Render manda. |
| `SECRETOS_CLAVE` | clave Fernet propia | clave Fernet **distinta** | Cifra lo que se guarda en la base y no puede quedar legible: hoy, las credenciales de MercadoPago de cada sindicato para el módulo **Eventos** (`secretos.py`). Se genera con `python -c "from secretos import generar_clave; print(generar_clave())"`. No se deriva de `SESSION_SECRET` a propósito: rotar ese secreto no tiene que dejar ilegibles las credenciales. **Si se pierde o se cambia, las credenciales guardadas dejan de leerse**: el cobro de esos sindicatos pasa a apagado y plataforma las vuelve a cargar. Sin la variable, plataforma no puede guardar credenciales (aviso `E-EVENTO-02`) y los eventos con precio no se pueden publicar; los gratuitos andan igual. |
| `DIDIT_API_KEY` | clave de Didit (sandbox `sk_test_` mientras sea demo) | clave de Didit | Verificación de identidad (`identidad.py`). La usan dos herramientas de `/entornos` y, desde 2026-12, el módulo **Afiliación en línea** de la app (`/afiliarme`). Sin ella el módulo no deja generar el QR ni verificar (`E-AFIL-12`): se puede prender igual, pero el delegado ve «todavía no está disponible». Cada verificación completa se paga. |
| `MP_MOCK` | — | `1` mientras no haya credenciales reales | Simula MercadoPago: el pago se hace en una página propia y entra por el mismo camino que el aviso real. Vale para la Fiesta de `/entornos` y para **todos** los sindicatos del módulo Eventos. Las `MP_ACCESS_TOKEN` / `MP_WEBHOOK_SECRET` del entorno son solo de la herramienta vieja (`/fiesta`): el módulo usa las credenciales de cada sindicato, que carga plataforma. |

`DATABASE_URL` es obligatoria en los dos servicios: la app no tiene otro motor.

### Ajustes de conexiones y del Panel Sindical (opcionales)

Todas tienen un default razonable y no hace falta cargarlas; existen para
poder mover un techo sin tocar código (cuelgue de Pruebas del 2026-09-18,
`docs/chat/2026-09-19-cuelgue-dashboard-conexiones.md`). Van por proceso: con
`--workers N` cada worker tiene su propio pool y su propio cupo.

| Variable | Default | Qué hace |
|----------|---------|----------|
| `DB_POOL_SIZE` | `5` | Conexiones fijas del pool. |
| `DB_MAX_OVERFLOW` | `5` | Conexiones extra que el pool abre en un pico. |
| `DB_POOL_TIMEOUT` | `5` | Segundos que un request espera una conexión libre antes de rendirse con un 503 (`E-SERVIDOR-01`). |
| `DB_STATEMENT_TIMEOUT_MS` | `15000` | Postgres corta cualquier consulta que pase de esto (503, `E-SERVIDOR-02`). `0` lo apaga; las migraciones nunca lo llevan. |
| `DB_IDLE_TX_TIMEOUT_MS` | `30000` | Postgres cierra una transacción abierta sin actividad. `0` lo apaga. |
| `DASHBOARD_CUPO` | `4` | Endpoints de agregados del Panel Sindical que corren a la vez en el proceso; el resto recibe un 503 (`E-SERVIDOR-03`). |
| `DASHBOARD_CUPO_ESPERA` | `2` | Segundos que un pedido espera un lugar del cupo antes del 503. |

La suma de `DB_POOL_SIZE + DB_MAX_OVERFLOW`, por cantidad de workers, tiene
que entrar en el límite de conexiones del plan de Postgres; con el cupo en 4 y
un solo worker no se llega ni a la mitad de un pool de 10. Si un script de
carga masiva (`cargar_lote_*`, `--limpiar`) necesita consultas de más de 15 s,
correrlo con `DB_STATEMENT_TIMEOUT_MS=0`.

## Ingreso con Google (opcional)

«Continuar con Google» deja ingresar con Google a quien YA tiene cuenta (afiliado
o empresa) cuyo mail ya está cargado en la app. No crea cuentas, no reemplaza la
clave y no alcanza al panel del sindicato. Es un flujo de servidor (OAuth 2.0 /
OpenID Connect): la CSP no cambia y no se carga nada de Google en las pantallas.

**Crear el cliente OAuth** (una vez por entorno, en https://console.cloud.google.com):

1. Elegir o crear un proyecto (por ejemplo «Colm3na»).
2. *APIs y servicios → Pantalla de consentimiento de OAuth*: tipo **Externo**,
   nombre «Colm3na», mail de soporte, dominio autorizado. Scopes: solo `openid`
   y `email` (no sensibles, no hace falta verificación de Google). Mientras
   esté en «Pruebas» solo entran los mails cargados como usuarios de prueba:
   para abrirlo a todos hay que **publicar** la app.
3. *Credenciales → Crear credenciales → ID de cliente de OAuth*: tipo
   **Aplicación web**.
   - *Orígenes de JavaScript autorizados*: no hace falta ninguno (no se usa
     JavaScript de Google).
   - *URIs de redireccionamiento autorizados* — EXACTAS, con `https` y sin barra
     final:
     - Pruebas: `https://pruebas.micolmena.com.ar/ingresar/google/callback`
     - Demo: `https://demo.micolmena.com.ar/ingresar/google/callback`
     - Local: `http://localhost:8000/ingresar/google/callback`
4. Copiar el ID de cliente y el secreto a `GOOGLE_CLIENT_ID` y
   `GOOGLE_CLIENT_SECRET` del servicio de Render (en local, al `.env`) y
   reiniciar. La URL de retorno que la app manda sale de `entorno.URLS` según
   `ENTORNO`: tiene que coincidir letra por letra con la registrada, si no
   Google responde `redirect_uri_mismatch`.

**Sin las variables** (o con una sola) el ingreso con Google no existe: el botón
no se muestra y `/ingresar/google`, `/ingresar-empresa/google` y
`/ingresar/google/callback` responden 404. Es el estado de hoy en todos los
entornos hasta que se creen los clientes.

**Panel del sindicato** (`/admin`, «Continuar con Google» debajo de la clave): la
vuelta es la MISMA `/ingresar/google/callback`, así que las URIs de Google no
cambian. El mail del operador es de su cuenta (`CuentaPanel.mail`): lo carga
quien da el alta (campo «Mail (opcional)» de Áreas y Usuarios y del alta de
plataforma, solo si la cuenta no tenía uno) o la persona en «Tu cuenta» → «Tu
mail»; además vale el mail que el sindicato cargó en el padrón
(`mail_padron`) si la persona está empadronada en alguno de sus sindicatos. Con
una clave transitoria (alta o restablecimiento) Google no entra: hay que elegir
la clave primero. **Una persona, una identidad**: el panel también reconoce a la
operadora por su cuenta de afiliado del mismo CUIL (su `sub` de Google o su mail
declarado y confirmado), si esa cuenta prueba la identidad: mail del padrón,
recibo propio leído por la IA o confirmación presencial del sindicato. Con una
cuenta de afiliado de nivel 1 o con un mail solo tipeado, no: hay que cargar el
mail en «Tu cuenta» del panel. El afiliado respaldado que entra con Google ata
también su cuenta del panel.

**Cómo identifica**: la verificación del mail la hace Google (`email_verified`);
la app lo busca en la ficha de las cuentas ya registradas (con clave), en
cualquiera de sus mails: el declarado (confirmado o no), el del padrón y el de
contacto (en la empresa, los de sus altas por sindicato). Tiene que ser de UNA
sola cuenta entre todas las del rol: sin cuenta, o en más de una, vuelve al login
con un aviso. **No hace falta el canal de mail** (Resend): Google es la
confirmación. Al entrar, el mail queda como declarado y confirmado (salvo que ya
haya otro declarado distinto) y se guarda el `sub` de Google; desde entonces se
reconoce a la cuenta por él aunque el mail cambie. Cuando el sindicato restablece
la clave de una cuenta, se corta el vínculo con Google y se borran sus mails
declarado (y, en el afiliado, el de contacto): la persona los vuelve a cargar.

## Afiliación en línea y Eventos (módulos opt-in)

Los dos módulos nacen **apagados** en todos los sindicatos. Los prende plataforma en la
ficha del sindicato, como cualquier otro. Qué hace falta en el entorno para que sirvan:

**Afiliación en línea** (`afiliacion_online`, plan `PLAN_AFILIACION_ONLINE.md`)

1. `DIDIT_API_KEY` cargada (verificación de identidad) y `ANTHROPIC_API_KEY` con
   `MOCK_EXTRACTOR` en `0` (lectura del recibo). Con el mock prendido el recibo «se lee»
   simulado: sirve para mostrar el recorrido, no para afiliar.
2. `RESEND_API_KEY` y `MAIL_REMITENTE`: el mail es el canal por el que la persona
   confirma su dirección y por el que se entera de que la aceptaron (con el enlace para
   elegir su clave). Con el canal apagado el recorrido anda, pero el mail queda sin
   confirmar y el aviso de aceptación no sale: el sindicato tiene que avisarle por otro
   medio y la persona se registra por `/ingresar` (ya está en el padrón).
3. En el panel del sindicato, el Super Admin carga en Afiliaciones → Configuración el
   **porcentaje de la cuota** y revisa el texto que acepta la persona. Sin porcentaje no
   hay QR. El texto que viene es de muestra, transitorio hasta que lo revise Legales.
4. En Trabajadores, marcar quiénes son **delegados**. Solo ellos ven «Afiliar» en la app.

Las fotos del DNI, la selfie y el recibo se guardan en la base **solo hasta que el
sindicato resuelve** la solicitud (o 30 días, lo que pase antes), y cada vez que alguien
del sindicato abre una queda registrado.

**Eventos** (`eventos`, plan `PLAN_EVENTOS.md`)

1. `SECRETOS_CLAVE` cargada (ver la tabla de variables). Sin ella solo se pueden publicar
   eventos gratuitos.
2. Para cobrar, el sindicato crea su aplicación de **Checkout Pro** en MercadoPago y le
   pasa a Colm3na, por un canal de confianza, el Access Token y la clave secreta del
   webhook. Las carga un **usuario nominal de plataforma** en la ficha del sindicato →
   «MercadoPago de Eventos». Se guardan cifradas y no se vuelven a mostrar: la pantalla
   solo dice que están, quién las cargó y cuándo.
3. En MercadoPago, la URL de avisos (webhook) de esa aplicación es la del sindicato:
   `https://<host>/api/eventos/mp/webhook/<id del sindicato>` (la ficha la muestra para
   copiar). Cada sindicato tiene la suya: un aviso firmado con el secreto de otro no pasa.
4. Mientras no haya credenciales, `MP_MOCK=1` deja probar el recorrido completo con el
   pago simulado. **En un entorno con sindicatos reales, `MP_MOCK` no va.**

La plata va de MercadoPago a la cuenta del sindicato: Colm3na no cobra comisión ni toca
fondos. Un pago hecho se devuelve desde MercadoPago, no desde el panel.

La herramienta vieja de `/entornos` (`/fiesta`, eventos sin sindicato) sigue igual y
separada: usa las `MP_*` del entorno y no existe en la Demo.

## Paso a paso — crear Pruebas (una vez)

1. **New → Postgres**: nombre `mitrabajo-pruebas-db`, misma región que la
   base de demo, plan Basic más chico. Copiar la Internal Database URL.
2. **New → Web Service**, mismo repo, Branch `main`, nombre
   `mitrabajo-pruebas`, plan Starter, con la configuración común de arriba
   y las variables de la columna "Pruebas".
3. El primer deploy corre `alembic upgrade head` solo (Pre-Deploy) y deja
   el esquema creado, vacío. **No aparece ningún sindicato fantasma**: el
   seed histórico de AEFIP ya no se siembra solo.
4. Datos, desde la **Shell** del servicio `mitrabajo-pruebas`:
   ```
   python cargar_marca_plataforma.py
   python cargar_demo.py
   python cargar_lote_sindicato.py --sindicato "Obrera"
   python cargar_bancaria.py
   ```
   `cargar_marca_plataforma.py` va PRIMERO y no es opcional: el logo y los
   colores de Colm3na viven en la base, no en el repo, así que sin él todas
   las pantallas caen al placeholder `static/logo_mitrabajo.svg` y el
   entorno no se ve como la demo.
5. Projects → New Project "Mi Trabajo" → Environments "Demo" y "Pruebas";
   mover cada servicio y base al suyo (solo organización).

## Paso a paso — convertir el servicio original en Demo (una vez)

Hacerlo **antes** de pushear a `main` algo que no deba llegar a la demo.

1. Settings → Build & Deploy → **Branch: `demo`**. Dispara un redeploy;
   es inocuo si `demo` y `main` apuntan al mismo commit en ese momento.
2. Mismo lugar → **Pre-Deploy Command**: `python -m alembic upgrade head`.
3. Environment → agregar `ENTORNO=demo`.
4. Settings → Name: `mitrabajo-demo` (la URL `.onrender.com` no cambia al
   renombrar; Render avisa si fuera a cambiar).
5. Base de demo → Backups: confirmar que el backup diario está activo y
   anotar la retención del plan.

## Promover una versión a la demo

Todo lo que se pushea a `main` va a Pruebas solo. A la demo llega
únicamente con:

```
python promover_demo.py
```

Hace backup de la base de demo (`pg_dump`, necesita `DEMO_DATABASE_URL` =
External Database URL de `mitrabajo-db` en el `.env` local), mergea `main`
en `demo`, crea el tag `demo-AAAA-MM-DD-vX.Y.Z` y pushea; Render redeploya
la demo. `--solo-pr` imprime el link del Pull Request `main → demo` en vez
de mergear (flujo con aprobación); `--sin-backup` para promover sin copia
(no recomendado). Los dumps quedan en `backups/` (gitignored).

**Regla**: sobre `demo` nunca se programa; solo recibe merges de `main`.
Un arreglo urgente para la demo se hace en una rama desde `demo`, se
mergea a `demo` y enseguida `demo → main`.

## Revertir la demo
- Rápido, sin código: en Render, Deploys → el deploy anterior → **Rollback**.
- Con código: `git revert` del merge en `demo` + push (Render redeploya).
  Si la versión revertida traía una migración, la base conserva la columna
  nueva sin uso; no pasa nada, y se la lleva la próxima promoción.

## Regenerar los datos de Pruebas
Pruebas se ensucia y se regenera, nunca se restaura desde demo como
rutina. En la Shell de `mitrabajo-pruebas`:
```
python cargar_lote_sindicato.py --sindicato "Obrera" --limpiar
python cargar_lote_sindicato.py --sindicato "Obrera"
```
(y lo mismo con `cargar_bancaria.py`). Para empezar de cero de verdad:
borrar y recrear `mitrabajo-pruebas-db`, actualizar `DATABASE_URL` y
redeployar; el Pre-Deploy recrea el esquema. En ese caso volver a correr
también `python cargar_marca_plataforma.py`, que es lo único que repone la
marca de Colm3na.

### Llenar una encuesta con respuestas sintéticas
Para mostrar el módulo Encuestas hace falta volumen: con cinco respuestas
el umbral esconde los cortes y el dashboard queda vacío. El script NO crea
la encuesta —esa la arma una persona en el panel, con sus preguntas— sino
que le pone adentro las respuestas. En la Shell de `mitrabajo-pruebas`:
```
python cargar_encuesta_sintetica.py --sindicato "La Bancaria"        # ensayo
python cargar_encuesta_sintetica.py --sindicato "La Bancaria" --si
```
**Sin `--si` no escribe nada**: imprime el padrón, cuántos van a responder,
cuántos avisos se marcan leídos y qué seccional va a quedar más
disconforme. Opciones: `--respuestas 85` (total de personas que tienen que
quedar con la encuesta respondida, contando las que ya respondieron),
`--leidas 90` (porcentaje de los avisos que queda leído), `--encuesta 12`
(si el sindicato tiene más de una publicada) y `--semilla`.

Las respuestas se reparten **Pareto** (una opción dominante y una cola que
cae, que es lo que devuelve una encuesta real) y **distinto por seccional**
—una queda claramente peor y otra claramente mejor—, para que el filtro por
seccional del dashboard muestre algo y no tres curvas iguales. Se escriben
con la misma función que corre cuando contesta una persona, así que no
dejan la base en un estado que la app no sepa producir; lo único que se
ajusta después es el DÍA, repartido entre los ya corridos de la ventana
para que la curva de ritmo no sea un punto solo.

### Copiar los datos de la demo a Pruebas (excepción)
Cuando la demo tiene datos y usuarios que los scripts todavía no saben
reproducir, se puede clonar entera. **Es la excepción, no la rutina**: lo
normal es regenerar con los lotes, que no dependen de que otra base esté
sana. Desde la PC, con `DEMO_DATABASE_URL` y `PRUEBAS_DATABASE_URL` en el
`.env`:
```
python clonar_demo_a_pruebas.py                      # ensayo, no toca nada
python clonar_demo_a_pruebas.py --si-borrar-pruebas  # lo hace
```
Lee la demo (solo lectura), guarda el dump en `backups/` y lo restaura
sobre Pruebas. Después, `python -m alembic upgrade head` en la Shell de
`mitrabajo-pruebas` por si la demo venía de una versión anterior.

El script **solo copia demo → Pruebas y no se puede invertir**: el destino
tiene que decir "pruebas" en su URL, el origen no, las dos tienen que ser
distintas y hay que pasar `--si-borrar-pruebas` a propósito. Escribir un
dump sobre la demo sería el peor accidente posible del proyecto y ninguna
de esas guardas se saltea con un flag.

**Antes de usarlo, mirar qué hay en la demo**: hoy son datos sintéticos. Con
trabajadores reales, copiarlos a un entorno con otros secretos y más gente
con acceso deja de ser inocuo — los recibos son datos personales.

## Regularizar CUIL/CUIT (módulo 11)

Desde el 2026-10-10 las altas exigen el dígito verificador del CUIL/CUIT
(`PLAN_CUIT_MOD11.md`). Las bases que ya existían tienen números que no lo
cumplen: los de la demo de antes (`20111111110`, `30999888776`...), los que
cargaron a mano los testers (`27999999999`) y los de los lotes sintéticos.
`regularizar_cuit.py` convierte los dos primeros a un número válido **en
todas las tablas a la vez**; los de los lotes quedan como están (siguen
pudiendo entrar: los logins no validan el verificador).

**Cuándo**: en cada entorno, apenas se despliega la versión que trae la regla
(el Pre-Deploy ya crea la tabla `cambioidentificador`). Hasta que se corre,
los accesos de la demo de `CLAUDE.md` (los números nuevos) no existen en esa
base. Correrlo en un momento tranquilo: con `--si` toma un candado de
escritura sobre las tablas mientras dura (segundos a un minuto).

**Las sesiones abiertas NO caducan solas a los 15 minutos**: la sesión se
renueva con cada pedido, así que una persona que está usando la app sigue
escribiendo con el número VIEJO (un recibo, una suscripción push) aunque la
conversión ya haya terminado. Por eso, después de aplicar: esperar **al menos
15 minutos SIN actividad** de esas personas (o hasta el día siguiente), volver
a correr `diagnostico` y aplicar los `RESTO` que aparezcan (paso 2).

**Desde la PC**, con la External Database URL del entorno (la planilla se
abre en Excel, y el backup queda en la PC):
```
set DATABASE_URL=<External Database URL>      (PowerShell: $env:DATABASE_URL="...")
set ENTORNO=pruebas
python regularizar_cuit.py diagnostico
```
**Definí `ENTORNO` siempre.** Sin esa variable la herramienta avisa (en los
dos comandos) que la traza y la planilla van a decir `local`. Y al empezar,
`diagnostico` y `aplicar` imprimen **contra qué base van** (host y nombre) y
en qué entorno: mirá esa línea antes de seguir.

**La planilla sabe de qué entorno es**: `diagnostico` escribe el entorno en la
última columna (`entorno`) de cada fila, y `aplicar --si` **se niega** si el
entorno actual (`ENTORNO`) no es el de TODAS las filas: es la red contra
aplicar la planilla de Pruebas sobre la demo. En el ensayo solo avisa. Una
planilla vieja, sin esa columna (o con celdas vacías), no dice de dónde viene:
con `--si` hay que confirmarlo con `--entorno pruebas` (el actual).

1. **Diagnóstico** (no escribe nada): imprime cuántos números inválidos hay
   por tabla y por origen, y deja `regularizacion_cuit_pruebas.csv` (con `;`,
   para el Excel de Argentina). Una fila por número: el nuevo propuesto, el
   origen (`demo` = el nuevo exacto de `identificadores_demo.py`; `manual` =
   el mismo número con el verificador corregido; `lote` y `lectura` = no se
   tocan; un CUIT leído de un recibo sin que nadie lo haya cargado a mano,
   tampoco: es `lectura`), a quién pertenece y en qué tablas aparece. Una
   celda de texto que empieza con `=`, `+`, `-` o `@` sale con un `'` adelante
   (para que Excel no la tome por una fórmula: el nombre lo escribe el afiliado);
   al leer la planilla ese `'` se saca de `anterior` y `nuevo`.
2. **Revisar la planilla.** Llegan con `convertir=si` los `demo` y los
   `manual` sin problemas. En la columna `convertir` vale `si`, `s`, `x`, `1`,
   `true` o `verdadero` (sin importar mayúsculas ni tildes); cualquier otra cosa
   no convierte. Las filas con `no` y un `motivo`:
   - `COLISION` (el número corregido ya es de otra persona, o dos viejos dan
     el mismo): si son dos personas distintas, copiar la `alternativa` en
     `nuevo` y poner `si`. Si fueran la MISMA persona con un dígito mal
     tipeado, la herramienta no fusiona: se resuelve a mano.
   - `ANOMALIA`: es un CUIL cargado con prefijo de empresa (o un CUIT con
     prefijo de persona donde se espera una empresa). Corregirle el
     verificador no lo arregla: se corrige a mano el dato.
   - `LOTE`, `LECTURA`, `SIN_CORRECCION`, `FORMATO`: ver el encabezado de
     `regularizar_cuit.py`.

   Con `si` y el motivo **`RESTO`**: ese número ya se convirtió en una corrida
   anterior (la traza lo dice) y volvió a aparecer, porque un pedido que
   estaba en vuelo escribió con el número viejo justo después del COMMIT. Es
   la misma persona o empresa: se completa lo que quedó atrás. Si hay una fila
   del número viejo y otra del nuevo en una columna única (`cuentatrabajador`,
   `cuentaempleador`), `aplicar` se niega y hay que juntarlas a mano.

   **Si el número cumple el verificador pero es de otra persona** (o de otra
   empresa: se cargó mal el DNI, o se le asignó a quien no era), ni el panel
   (E-IDENT-03) ni el diagnóstico lo tocan, porque para ellos es un número
   válido. Se renumera con `--permitir-validos`: se agrega a mano a la planilla
   una fila con ese `anterior`, el `nuevo` y `convertir=si` (las columnas
   `entorno`, o `--entorno`, igual que en las demás). Sin la opción, `aplicar` la
   rechaza y el mensaje dice que existe. Las garantías son las de siempre: el
   nuevo tiene que ser válido, del mismo tipo (CUIL por CUIL, CUIT por CUIT) y
   estar libre (si ya existe en cualquier tabla, la herramienta no fusiona), y
   la conversión es la misma transacción con la misma verificación. En
   `cambioidentificador` queda con `origen = renumeracion`.
3. **Ensayo**: `python regularizar_cuit.py aplicar --planilla regularizacion_cuit_pruebas.csv`
   hace la conversión entera dentro de una transacción, muestra qué cambiaría
   (y cuántas filas tomó de la planilla) y la deshace. No escribe nada ni
   hace backup.
4. **Aplicar**: el mismo comando con `--si --quien SDN`. Primero valida todo lo
   que no escribe; recién después hace un `pg_dump` (no convierte sin copia).
   El dump queda en `backups/` (la misma carpeta que usa `promover_demo.py`, que
   el `.gitignore` cubre; `--directorio-backup <carpeta>` elige otra), con
   permisos 0600, y el informe imprime su ruta completa. Después convierte
   todo en una transacción con las tablas bloqueadas para escritura. Verifica antes de confirmar que cada
   número nuevo quedó exactamente donde estaba el viejo, y deja una fila por
   número en `cambioidentificador` (quién, cuándo, cuántas filas). Si algo no
   cierra, deshace todo. Un aborto antes del backup no deja ningún `.dump`; si
   algo falla después, la herramienta dice dónde quedó (lleva datos
   personales: borrarlo).
5. Al final imprime **las personas y empresas cuyo número cambió**: tienen
   que enterarse, porque entran con el nuevo. **No alcanza con correr el
   diagnóstico enseguida**: esperar al menos 15 minutos sin actividad de esas
   personas (o hasta el día siguiente; ver "Las sesiones abiertas" arriba),
   volver a correr `diagnostico` y aplicar los `RESTO` que aparezcan. Recién
   cuando da 0 `manual`, 0 `demo` y ningún `RESTO` terminó.

Las bitácoras (`logplataforma`, chats de trámites, eventos) NO se reescriben:
dicen lo que pasó con el número de ese momento, y `cambioidentificador`
permite seguirlo hasta el nuevo. Un CUIL/CUIT ya cargado tampoco se cambia
desde las ediciones del panel (E-IDENT-03): cambiarlo en una sola tabla
cortaba la cuenta, los recibos y los trámites de la persona. Esta herramienta
es la única vía.

## Achicar las imágenes ya cargadas

Desde el 2026-11-05 toda imagen que se sube se achica en el servidor
(`imagenes.py`). Lo que ya estaba guardado sigue pesando lo que pesaba (el
logo de La Bancaria, ~1 MB, viaja en cada pantalla). `achicar_imagenes.py` lo
pasa por la misma función con el perfil de cada columna: logos y firma de
sindicato, logo de Colm3na (claro y oscuro), foto de perfil de afiliado y de
empresa, imágenes de noticias y beneficios y adjuntos que son imagen
(notificaciones, notas y respuestas de trámites, de afiliado y de empresa).

**Qué hace y qué no**
- Solo toca lo que supera el peso objetivo de su perfil (logo y perfil 100 KB,
  firma 150 KB, publicación y adjunto 400 KB) y solo escribe si el resultado
  pesa a lo sumo el 90 % del original: una segunda corrida no cambia nada.
- SVG, PDF y todo lo que `ImagenInvalida` rechaza (una imagen que no se abre,
  de más de 8 MB) queda como está y se lista al final.
- Noticias y beneficios: se regenera la versión normalizada (`*_norm`) desde la
  achicada. El sello de versión de los logos (`logo_v`) sale del largo en
  bytes, así que cambia solo y rompe el caché del navegador.
- Una transacción por fila, con su commit (un Job no puede dejar una
  transacción abierta más de 30 s). No hay tabla de trazas: **el log del Job es
  la traza** (una línea por fila, `peso antes -> después`). Guardarlo.

**Respaldo**: antes de escribir, confirmar que existe el backup diario de la
base en Render (consola → la base → Recovery) y anotar su fecha. Si hubiera que
volver atrás: «Recovery» → recuperación a un punto en el tiempo anterior a la
corrida (crea una base nueva; no pisa la actual) y, con ella, copiar las
columnas afectadas. Las imágenes originales no se guardan en otro lado.

**Cómo se corre** (en cada entorno, con el código ya desplegado; en Pruebas es
un Job de Render dentro del servicio, como `regularizar_cuit.py`). Desde
`render_admin.crear_job`:
```
python achicar_imagenes.py diagnostico
python achicar_imagenes.py aplicar                      # ensayo, no escribe
python achicar_imagenes.py aplicar --si --quien SDN     # escribe
python achicar_imagenes.py diagnostico                  # el después
```
`--tabla sindicato` (o `sindicato.logo_datos`) limita la corrida a una tabla o
columna. Al empezar imprime contra qué base va: mirarla antes de seguir.

**Demo**: no se toca hasta que su código llegue con la próxima promoción
(`promover_demo.py`); recién ahí se corre el mismo Job (los cuatro comandos,
en ese orden) en el servicio `mitrabajo-demo`.

## Primera clave de un usuario inicial de plataforma

Los usuarios iniciales de plataforma nacen sin clave utilizable (`clave_hash`
vacío: no entran por ninguna puerta). En una base nueva, o en una ya desplegada
cuando la migración `a8c1e5d3b7f9` anula la clave sembrada que seguía vigente,
la primera clave sale de uno de dos caminos:

1. **Lo normal**: otro superadmin entra a `/plataforma/usuarios` y usa
   «Resetear clave» sobre ese usuario. La clave que escribe es transitoria (vence a
   los 7 días) y se pasa por fuera de la app.
2. **Arranque** (ningún superadmin puede entrar): desde la Shell o un Job del
   servicio de Render, o en local:

   ```
   python clave_inicial_plataforma.py snavello                     # ensayo, no escribe
   python clave_inicial_plataforma.py snavello --si --quien NOMBRE # aplica
   ```

   Necesita las variables del servicio (`DATABASE_URL`, `SESSION_SECRET`,
   `PLATAFORMA_PASSWORD`): la Shell de Render ya las tiene; en local, el `.env`.
   Genera una clave al azar, la muestra **una sola vez** por pantalla (copiarla
   en ese momento), obliga a elegir una propia en el primer ingreso y deja el
   hecho en la bitácora de plataforma, sin la clave. Solo sirve para un usuario
   de plataforma existente y activo.

## Backup manual de la base de demo
Desde la PC de desarrollo, con el Docker local levantado (trae `pg_dump`
sin instalar nada):
```
docker compose exec -T postgres-dev pg_dump "<External Database URL de mitrabajo-db>" -Fc > backups/demo-AAAA-MM-DD.dump
```
Restaurar en una base descartable: `pg_restore -d "<URL destino>" --clean --if-exists archivo.dump`.

## Accesos de la demo
- Plataforma:  /plataforma  → CUIT 20000000000 + `PLATAFORMA_PASSWORD` del entorno
- UOM:         /admin        → CUIT 20111111120 / uom-demo
- Gastronómica:/admin        → CUIT 20222222223 / fega-demo
- La Bancaria: /admin        → CUIT 20333444551 / bancaria-demo
- Trabajador:  /ingresar     → CUIL 20111111112 (UOM); pluriempleo 27222222228
- Empresa:     /ingresar-empresa → CUIT 30999888778 (UOM); multisindicato 30111222335

## Inspeccionar la base con SQL
Con la External Database URL de cada base, cualquier cliente Postgres
(DBeaver recomendado). La de demo, con cuidado: es la que ven los
sindicatos.

## Migrar a otro Postgres en el futuro
`pg_dump` + `pg_restore` y cambiar solo `DATABASE_URL`. El código no se
toca; Alembic deja el esquema versionado y portable.
