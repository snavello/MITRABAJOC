# PLAN_XSSK.md — De XSK a XSSK: evaluación, adecuaciones y agregados

**Estado: ACORDADO con SDN el 2026-12-01.** Las diez decisiones (K1 a K10)
están respondidas, de a una, en la sección 8. La comprobación del bloque 0
se hizo en parte el mismo día (sección 1.1): corrigió varias cosas de la
propuesta y dejó sin comprobar todo lo que pide red. Desde acá este plan no
se edita: el avance va en la bitácora y en `CLAUDE.md`.

Pedido de SDN: en los últimos dos meses se publicaron muchas fallas y se
actualizaron muchos procedimientos de seguridad; conviene revisar y
actualizar XSK —en adelante **XSSK**— y después volver a revisar todo el
ecosistema, incluido Cloudflare, que ya está delante de Pruebas. Primero la
evaluación de adecuaciones y agregados; después la ejecución.

`PLAN_XSK.md` (2026-09-20) no se edita: este plan lo continúa.

## 1. Cómo se hizo esta evaluación y qué límites tiene

| Fuente | Qué aporta | Confianza |
|---|---|---|
| El registro de XSK (`xsk/`, 23 hallazgos, 15 corridas) | dónde quedó el kit | firme |
| El código en `main` (commit `43efdde`) | qué creció desde el mapa | firme |
| `pip-audit` sobre `requirements.txt`, corrido hoy | avisos de las dependencias fijadas | firme |
| API de GitHub (solo lectura) | configuración del repositorio | firme |
| Cuatro investigaciones en la web (stack, cadena de suministro, perímetro y terceros, estándares/IA/ley) | qué cambió afuera desde septiembre | salieron de resúmenes de búsqueda; **contrastadas con la fuente primaria el 2026-12-01** (sección 1.1) |

Las pistas de esas cuatro investigaciones, con dónde confirmar cada una, están
en `docs/chat/2026-12-01-xssk-pistas-externas.md`; el resultado de
confirmarlas, en `docs/chat/2026-12-01-xssk-pistas-verificadas.md`.

Dos límites que condicionan la ejecución:

- **Desde una sesión de Code en la nube no se llega a Pruebas** (ni por el
  dominio nuevo ni por la URL de Render), ni a las API de Cloudflare y
  Render: la red de la sesión lo bloquea. La pasada dinámica y la de
  configuración necesitan que se abra esa red o correr desde otro lugar (K6).
- Lo externo se confirma contra la fuente primaria antes de volverse test o
  hallazgo. Principio 5 del método: lo que no se puede probar no se afirma.

### 1.1 Comprobación del 2026-12-01

Una segunda sesión repitió las mediciones y contrastó las pistas. **Tampoco
corrió en la PC de SDN**: era otra sesión de Code en la nube, sin `.env` y
con la misma red cerrada hacia Pruebas, Demo, Render y Cloudflare. K6 sigue
como está; lo que pide red espera.

| Qué | Resultado |
|---|---|
| Lo medido en el código | vuelto a medir con `archivo:línea`; se sostiene. Una cifra estaba mal: son **492 rutas** y 30 con archivos, no 362 y 25 (sección 2) |
| Dependencias | `pip-audit` repetido: 82 avisos en los mismos tres paquetes. Resuelto qué versiones los corrigen y qué arrastran (sección 7, bloque 1) |
| Repositorio | protección de ramas, reglas, alertas y escaneo de secretos: comprobados por la API. Permisos de Actions, colaboradores, claves de despliegue, secretos y webhooks: la sesión en la nube no puede consultarlos |
| Pistas externas | 43 pistas: 25 confirmadas, 4 confirmadas en parte, 9 corregidas, 2 descartadas, 3 sin comprobar |
| Perímetro, DNS, Cloudflare, Render, modelo de IA configurado en cada entorno | **sin comprobar** |

Qué alcanza una sesión de Code en la nube, medido: OSV, PyPI, python.org,
postgresql.org, la documentación de Render, Cloudflare y Anthropic, y la API
de GitHub en lo que no es administración. No alcanza Pruebas ni Demo (por
ninguna de sus direcciones), ni las API de Render y Cloudflare, ni un
resolvedor de DNS.

El detalle de la comprobación de los seis puntos de la sección 6 no está en
el repositorio (K2).

## 2. Dónde quedó XSK

| Tema | Lo que dice el kit | Hoy |
|---|---|---|
| Mapa de la superficie (`mapa.md`) | 226 rutas, commit del 2026-09-20 | **492 rutas** (+118%); 30 reciben archivos. Contadas con `ast` sobre `main.py` en el commit `43efdde`: la primera cuenta, 362 y 25, estaba mal. El mismo 2026-12-01 entraron 4 más |
| Modelo de amenazas (`amenazas.md`) | 9 activos, 10 actores | no conoce Fiesta (pagos), Mesa de implementación, XSII, ingreso con Google, verificación de identidad, Laboratorio de modelos, Convenio y escalas, registro por mail |
| Última corrida | verificación del 2026-10-12 | 7 semanas y decenas de versiones sin ninguna corrida |
| Iteración 1 | ejes IDS, AUT, DAT, INF, DIS | sin cerrar: etapas 5 y 8 en curso; carga, backups, accesos y perímetro nunca se corrieron |
| Iteración 2 | ENT, IA, OBS, LEY | **nunca empezó** |
| Catálogo | 31 tests | IA tiene 1 (manual), OBS 1, LEY 2; la app pasó de 3 a 6 usos de IA más un laboratorio con otros proveedores |
| Estándares | OWASP Top 10 2021, ASVS 4.0 | vigentes: Top 10:2025 y ASVS 5.0 (numeración nueva); existen además los Top 10 de aplicaciones con LLM y de aplicaciones con agentes |
| `configuracion.md` | "dominio propio: falta", "no hay cuenta de Cloudflare", "proveedor de mail: falta" | hay dominio, Cloudflare delante de Pruebas y Resend |
| Entorno para romper | Pruebas ("datos sintéticos") | **Pruebas tiene datos reales** (Mesa de implementación, XSII) |
| Dependencias | H-0014 Parcial | `pip-audit` de hoy: avisos abiertos en tres paquetes, uno de ellos transitivo y sin fijar; en el CI la auditoría informa pero no frena |
| Vigilancia | no existe | nada avisa cuando sale un aviso del stack ni cuando la app crece sin pasar por el kit |

**Lectura**: XSK funcionó como campaña (septiembre y octubre: 23 hallazgos,
11 verificados) y no como rutina. El método no tiene ninguna pieza que lo
despierte cuando cambia el mundo o cambia la app. Esa es la adecuación
central; lo demás son consecuencias.

## 3. Qué cambió afuera (septiembre a noviembre de 2026)

Todo lo de esta sección quedó **contrastado con la fuente primaria el
2026-12-01**, con las citas en
`docs/chat/2026-12-01-xssk-pistas-verificadas.md`, salvo donde dice "sin
comprobar". Lo que la fuente corrigió ya está corregido acá.

**Stack**
- Lotes de avisos en librerías que leen archivos subidos por usuarios
  (imágenes y PDF). Medido con `pip-audit`: la app tiene versiones afectadas.
- Avisos en el framework web, entre ellos uno sobre el encabezado `Host`.
  Medido: la versión fijada está afectada; corregirlo es el salto mayor de
  versión que H-0014 dejó pendiente.
- Releases de seguridad del lenguaje (la rama 3.12 va por la 3.12.16, del
  2026-10-25) y de PostgreSQL 16 (16.16, del 2026-11-12, que pide recompilar
  las extensiones en C) posteriores a las versiones en uso.
- La versión que corrige la librería de imágenes es una mayor nueva, y la
  librería de embeddings fijada no la admite. El framework web se corrige
  recién en su rama 1.x, que pide una versión bastante más nueva del
  framework de la app.

**Cadena de suministro y desarrollo con agentes**
- Campañas que toman cuentas de GitHub con tokens robados y usan el CI para
  llevarse secretos (una activa desde el 2026-11-10, que además borra los
  registros de las corridas); paquetes de PyPI de SDK de IA con versiones
  maliciosas (dos casos confirmados en octubre y noviembre; el proyecto no
  depende de ninguno).
- GitHub endurece Actions: el 2026-12-02 aplica por defecto, en los
  repositorios públicos, el bloqueo de un disparador peligroso. Fijar las
  acciones por SHA es práctica recomendada, no una política que se haya
  visto escrita. Práctica nueva de referencia: instalar con hashes y dejar
  "enfriar" unos días toda versión nueva (pip y uv ya traen la opción).
- Fallas y técnicas contra agentes de programación: una publicación de mayo
  de 2026 describe ejecución de código con un clic al abrir con un agente un
  repositorio ajeno; skills y servidores MCP de terceros; paquetes
  inventados por el modelo. (La pista sobre un archivo de configuración de
  git se descartó: la fuente no la respalda.)

**Perímetro y terceros**
- Un PaaS de la misma categoría que Render informó el descifrado de
  variables de entorno de una parte de sus clientes y recomendó rotar todo:
  la rotación de secretos tiene que estar ensayada. Render sumó claves de API
  de alcance fino (2026-11-18); las claves creadas antes siguen alcanzando
  todos los workspaces de la cuenta.
- Render deja desactivar la dirección `onrender.com` de un servicio que
  tiene dominio propio; las reglas de IP entrante piden un plan superior.
- Cloudflare: la IP del visitante es la de `CF-Connecting-IP`, y solo vale
  si al origen no se llega por otro camino; en `X-Forwarded-For` lo que manda
  el cliente queda primero. El plan gratuito trae un solo conjunto de reglas
  gestionadas, **una** regla de límite de pedidos y cinco reglas propias.
  Hubo releases de emergencia del WAF en octubre y noviembre; los incidentes
  de octubre quedaron sin comprobar.
- Anthropic retira modelos viejos (uno el 2026-11-30, otro deprecado con
  retiro en enero de 2027) y una versión nueva de la API rechaza parámetros
  que antes aceptaba: un modelo retirado es una caída del servicio, no una
  molestia. Ningún modelo por defecto de la app está deprecado.
- La vida máxima de los certificados TLS baja por calendario (200 días hoy,
  100 en 2027, 47 en 2029).

**Estándares, IA y ley**
- OWASP Top 10:2025 (la cadena de suministro y el manejo de condiciones
  excepcionales pasan a ser categorías propias; SSRF entra en control de
  acceso). ASVS 5.0 cambia toda la numeración y trae el mapeo con la 4.0.3
  en los dos sentidos, así que K9 se puede hacer de forma mecánica.
- Top 10 de aplicaciones con LLM (edición 2026, del 2026-10-27) y de
  aplicaciones con agentes: suben el exceso de agencia y el consumo sin
  tope, y entra una categoría nueva sobre exposición del contexto oculto. Lo
  de la inyección por imagen y la exfiltración por Markdown quedó sin
  comprobar en la fuente.
- NIST SP 800-63B-4 (claves sin reglas de composición, con lista de claves
  filtradas, sin rotación periódica y con un mínimo de 15 caracteres cuando
  la clave es el único factor). La guía de OWASP para PBKDF2-SHA256 sigue en
  600.000 vueltas: las 300.000 vigentes son una decisión de SDN con medición
  (2026-11-05) y el registro tiene que decirlo como excepción aceptada (K8).
- Guía conjunta de varios organismos sobre adopción de IA con agentes
  (2026-05-01).
- Argentina: la Ley 25.326 sigue siendo la base. La guía de la AAIP sobre
  transparencia y datos personales para IA es de septiembre de 2024, no de
  2026. Los proyectos de reforma quedaron sin comprobar. El registro de
  bases sigue vigente y no se halló una obligación de notificar incidentes:
  LEY-04 se apoya en el contrato con cada sindicato y en las medidas
  recomendadas, no en un plazo legal.
- El tiempo entre que sale un aviso y que se explota es menor. Que el
  volumen de fallas publicadas se haya multiplicado quedó sin comprobar (no
  se pudo leer una cifra oficial): se conserva como motivo, no como dato.
  Parchear rápido pasa a ser un control en sí mismo.

## 4. Adecuaciones (lo que cambia de lo que existe)

| # | Adecuación | Detalle |
|---|---|---|
| A1 | **Nombre** | XSSK solo hacia adelante (K1, respondida): lo nuevo nace con la sigla nueva y lo que existe queda como `xsk`. Nada se renombra ni se reescribe. Los hallazgos conservan su número. |
| A2 | **Estándares** | Cada test y cada hallazgo referencian Top 10:2025, ASVS 5.0 y CWE; los de IA suman el Top 10 de LLM y el de agentes. Las referencias viejas se conservan en claves aparte (`owasp_2021`, `asvs_4`): nada se borra. |
| A3 | **Vigilancia, etapa nueva** | Tres relojes. *El mundo cambia*: una tarea diaria audita dependencias y avisa por Telegram. *El sistema cambia*: el mapa no puede quedar viejo (A4) y toda funcionalidad nueva pasa por el kit (A5). *El tiempo pasa*: los `verificado` se re-corren en cada promoción a la demo y, como mucho, cada 30 días. |
| A4 | **El mapa caduca** | Un test falla cerrado si una ruta, una cookie, un secreto o un servicio externo del código no figura en el mapa (mismo patrón que `test_fechas.py` o `test_imagenes.py`). El mapa pasa a generarse con un script, no a mano. |
| A5 | **Seguridad en cada plan** | Todo `PLAN_*.md` lleva una sección corta: rutas nuevas y su guardián, datos que toca, terceros, secretos, activo afectado. Formaliza el QA adversarial que ya se hace. |
| A6 | **Entornos** | Pruebas deja de ser "donde se puede romper" sin más: tiene datos reales (K3). |
| A7 | **Plazos por nivel** | Hoy un hallazgo solo "bloquea producción". Con datos reales en Pruebas hace falta un plazo de corrección por nivel (K5). |
| A8 | **Confidencialidad del registro** | Los hallazgos abiertos, con sus pasos para reproducirlos, viven en un repositorio público (K2). |
| A9 | **Qué puede hacer Code desde la nube** | `configuracion.md` dice cómo se corre lo dinámico y lo de configuración (K6), y registra dominio, Cloudflare, Resend y los terceros nuevos. Lo que alcanza y no alcanza una sesión en la nube está medido en la sección 1.1. |
| A10 | **Criterio de salida** | Se suman: mapa al día, ninguna dependencia con aviso Alto o Crítico sin plazo, origen cerrado detrás del perímetro, vigilancia andando. |
| A11 | **Motor y tablero** | El motor valida las claves nuevas; la solapa Seguridad muestra la antigüedad de la última corrida por eje y del mapa ("hace 71 días"). |
| A12 | **Escala de riesgo** | No cambia. Se agrega una marca `explotacion_activa`: sube la urgencia, no el riesgo. |
| A13 | **Auditoría de dependencias en el CI** | Pasa a frenar el PR, con una lista de excepciones explícita y con vencimiento. La herramienta se fija a una versión. |
| A14 | **Hallazgos a revisar** | H-0008 (se destraba con Cloudflare), H-0017 (falta Turnstile), H-0014 (empeoró), H-0007 (CSP), H-0019, H-0018, H-0010, H-0012, H-0023 y H-0009 (K8). |

## 5. Agregados

### 5.1 Activos y actores nuevos (re-relevamiento con SDN, de a una pregunta)

| # | Activo | Por qué |
|---|---|---|
| V10 | Dinero y entradas (Fiesta) | credenciales de cobro del sindicato, webhook, QR |
| V11 | Datos reales de implementación en Pruebas | archivos del sindicato con datos personales (Mesa, XSII) |
| V12 | Identidad verificada | selfie y documento en tránsito hacia un tercero |
| V13 | Claves de terceros | proveedores de IA, pagos, mail, identidad, avisos (amplía V8) |
| V14 | El perímetro y el dominio | cuenta de Cloudflare, DNS, registrador |
| V15 | La fábrica | repositorio, CI y la configuración de los agentes que escriben el código |

| # | Actor | Qué tiene |
|---|---|---|
| A11 | Agente de IA manipulado | una instrucción escondida en un repo, una página o un documento que lee un agente, de la app o de desarrollo |
| A12 | Cuenta de GitHub tomada | un token robado: empuja a `main`, que despliega solo |
| A13 | Proveedor comprometido | el PaaS o un proveedor de IA, con las variables o los datos que se le confían (amplía A9) |
| A14 | Atacante con IA | menos tiempo entre el aviso y la explotación |

### 5.2 Dos ejes nuevos (K4)

**PER — Perímetro.** Hoy es un solo test (INF-05). Cloudflare es un
componente con configuración propia, verificable por API.

| Test | Qué verifica |
|---|---|
| PER-01 | No se puede entrar al origen salteando el perímetro |
| PER-02 | La IP del visitante que usa la app para sus frenos no se puede falsificar |
| PER-03 | TLS estricto de punta a punta, HSTS, versión mínima, cookies `Secure` en todo entorno con HTTPS |
| PER-04 | Reglas gestionadas del WAF activas y reglas propias en ingresos, registro y rutas que gastan IA |
| PER-05 | Límite de pedidos en el borde, coherente con los frenos de la app |
| PER-06 | Nada que dependa de una sesión se guarda en caché |
| PER-07 | DNS: DNSSEC, CAA, ningún registro huérfano |
| PER-08 | Mail del dominio: SPF, DKIM y DMARC |
| PER-09 | Cuenta del perímetro: segundo factor, tokens mínimos, auditoría, bloqueo del registrador; y qué pasa si el perímetro cae |
| PER-10 | La app solo acepta sus dominios y no arma direcciones con el encabezado `Host` |

**CAD — Cadena de suministro y desarrollo con agentes.** Hoy son dos tests
dentro de INF (INF-01 e INF-04). Top 10:2025 la separa como categoría.

| Test | Qué verifica |
|---|---|
| CAD-01 | Toda dependencia, directa o transitiva, fijada y con hash |
| CAD-02 | La auditoría de avisos frena el PR y además corre todos los días |
| CAD-03 | Una versión nueva espera unos días antes de entrar, salvo parche de seguridad; toda dependencia nueva se verifica que exista y de quién es |
| CAD-04 | Acciones del CI por SHA, permisos mínimos, sin disparadores peligrosos |
| CAD-05 | La rama que despliega está protegida y los archivos que mandan piden revisión |
| CAD-06 | Cuentas y tokens con acceso al repositorio y al hosting: segundo factor, alcance mínimo, vencimiento |
| CAD-07 | Los secretos se pueden rotar: inventario con dueño y un ensayo hecho |
| CAD-08 | La configuración de los agentes de código (permisos, hooks, MCP, skills de terceros) está revisada y fijada con huella |
| CAD-09 | El JavaScript vendoreado tiene origen, huella y revisión de avisos |
| CAD-10 | El runtime y los binarios del sistema están en una versión con parches |

### 5.3 Tests nuevos en los ejes que ya existen

| Eje | Hoy | Se agregan |
|---|---|---|
| **IA** | 1 | IA-02 inyección por imagen y PDF en la lectura de recibos (batería de documentos adversarios) · IA-03 convenio: PDF envenenado y pregunta hostil · IA-04 agentes con herramientas: solo lectura, sin exceso de agencia, salida validada · IA-05 lo que devuelve la IA nunca se dibuja como HTML o Markdown activo · IA-06 tope de consumo por usuario, por IP y global en cada uso, con alarma de gasto · IA-07 qué dato viaja a qué proveedor · IA-08 modelos retirados, cambios de API y compatibilidad de cada uso con el modelo que se le elige (disponibilidad) · IA-09 contenido externo que entra a la IA y se publica solo · IA-10 pruebas automatizadas de ataque al modelo |
| **ENT** | 4 | ENT-05 SSRF en todo lo que sale a buscar una dirección · ENT-06 decodificadores de archivos: formatos permitidos, bombas, topes · ENT-07 webhook de pagos: firma, repetición, idempotencia · ENT-08 planillas CSV, de entrada y de salida · ENT-09 XSS almacenado en datos que carga un sindicato u operador · ENT-10 las condiciones excepcionales fallan cerrado |
| **IDS** | 6 | IDS-07 ingreso con Google · IDS-08 PIN, pases y cuentas propias de cada subsistema · IDS-09 política de claves y claves filtradas · IDS-10 segundo factor en plataforma y Super Admin |
| **AUT** | 4 | AUT-05 subsistemas con usuarios propios · AUT-06 las herramientas internas no existen fuera de Pruebas · AUT-07 alcance de seccional |
| **DAT** | 4 | DAT-05 datos reales fuera de producción · DAT-06 claves de terceros guardadas en la base · DAT-07 identidad y biometría: nada se guarda |
| **DIS** | 4 | DIS-05 la caída de un tercero degrada, no tumba |
| **INF** | 5 | INF-06 claves del hosting de alcance fino |
| **OBS** | 1 | OBS-02 un ataque en curso se ve · OBS-03 bitácora de acciones sensibles en los cuatro paneles · OBS-04 runbook de incidente ensayado · OBS-05 alguien se entera cuando sale un aviso del stack |
| **LEY** | 2 | LEY-03 encargados y transferencias internacionales · LEY-04 notificación de incidentes · LEY-05 transparencia sobre el uso de IA · LEY-06 retención y borrado · LEY-07 datos biométricos |

**El catálogo pasa de 31 a 87 tests, en 11 ejes.** El catálogo nunca se
recorta: INF-01, INF-04 e INF-05 quedan y apuntan a los tests que los
detallan.

## 6. Lo que no espera a la batería

La evaluación encontró seis puntos que conviene atender antes de terminar de
reescribir el kit. Se informaron a SDN en la sesión del 2026-12-01 y **no se
detallan acá**: el repositorio es público (K2). Entran al registro como
hallazgos en el bloque 1.

Comprobados el 2026-12-01: los seis se sostienen en todo lo que depende del
código, del repositorio y de las dependencias, con evidencia de archivo y
línea. Lo que depende de la red (si el origen responde sin pasar por el
perímetro, cómo está configurado el perímetro, qué versión quedó instalada
en el hosting) sigue sin comprobar. Aparecieron diez puntos nuevos, que
tampoco se detallan acá.

## 7. Ejecución, en bloques

Code planifica y coordina; el desarrollo, el QA y las corridas van con
agentes en paralelo. Cada bloque cierra con su línea en la bitácora.

| Bloque | Qué | Depende de |
|---|---|---|
| 0 | Comprobación con acceso real, en solo lectura, de lo que la evaluación dejó sin verificar; después, las decisiones, de a una. **Hecha en parte el 2026-12-01** (sección 1.1): falta todo lo que pide red | SDN, K6 |
| 1 | **Urgentes**: los seis puntos de la sección 6, cada uno con su hallazgo, su corrección y su test | K2, K6 |
| 2 | **El kit**: método v2, estándares, ejes y tests nuevos, motor, tablero, skill, y el repositorio privado de hallazgos (K2). Sin renombre (K1) | K4, K5 |
| 3 | **Re-relevamiento**: configuración, activos y actores con SDN, mapa generado del código con su test de caducidad, amenazas v2, alcance de la iteración 2 | bloque 2 |
| 4 | **Batería completa**, por eje: revisión y estático en local; dinámico contra Pruebas por el dominio nuevo; configuración por las API de Cloudflare, Render y GitHub | K3, K6 |
| 5 | Clasificación con SDN de a un hallazgo, correcciones por ranking, verificación | bloque 4 |
| 6 | Vigilancia andando: tarea diaria, avisos, re-verificación en cada promoción | bloque 2 |

Los bloques 1 y 2 van en paralelo (K7, respondida).

**Lo que le falta al bloque 0**, todo de solo lectura y desde una sesión que
corra de verdad en la PC: qué devuelven Pruebas y Demo por su dominio y por
la dirección de Render (cabeceras, TLS, marcas de las cookies); el DNS del
dominio (SPF, DKIM, DMARC, CAA, DNSSEC); la configuración de Cloudflare por
su API, con un token de solo lectura que hay que crear; el Start Command,
los dominios, la versión de Postgres y de Python, los nombres de las
variables y las librerías instaladas en Render; los permisos de Actions,
colaboradores, claves de despliegue y secretos de GitHub; y el modelo de IA
que cada uso tiene configurado en Pruebas y en Demo.

**Lo que la comprobación cambió del bloque 1**: la corrección de
dependencias no es subir tres números. La librería de imágenes arrastra a la
de embeddings, que está fijada exacta a propósito (hay que repetir la
medición del convenio), y el framework web pide un salto mayor del framework
de la app. Conviene partirlo en una mitigación inmediata y una subida con
sus pruebas (K10).

## 8. Decisiones

Las diez se respondieron el 2026-12-01, de a una y con las opciones a la
vista. SDN siguió la recomendación de Code en ocho; eligió otra cosa en K1
(el renombre, solo hacia adelante) y en K5 (plazos más holgados).

### Respondidas

- **K10 — Dependencias: una sola subida o en dos pasos** (SDN, 2026-12-01):
  **dos pasos**. Primero, lo que baja la exposición sin subir nada riesgoso:
  acotar qué archivos de imagen se aceptan y subir la librería de PDF, que no
  arrastra a ninguna otra. Después las subidas grandes, cada una en su PR y
  con sus pruebas: la de imágenes, que va con la librería de embeddings y la
  medición del convenio repetida, y la del framework web. Recién con las tres
  al día la auditoría de dependencias del CI pasa a frenar el PR (A13).
- **K9 — Estándares nuevos** (SDN, 2026-12-01): **migrar todo, conservando
  las referencias viejas**. Los 31 tests y los 23 hallazgos suman la
  referencia a Top 10:2025 y ASVS 5.0; la de 2021 y 4.0 queda en claves
  aparte y nada se borra. Se hace con un script sobre los dos mapeos (el de
  ASVS viene en su repositorio; el del Top 10 es una tabla de diez filas) y
  una revisión. Lo nuevo nace ya con los estándares vigentes.
- **K8 — PBKDF2 a 300.000 frente a la guía de 600.000** (SDN, 2026-12-01):
  **excepción aceptada y registrada**. H-0009 deja de figurar como
  solucionado y pasa a aceptado, con el motivo (la medición del 2026-11-05:
  a 600.000 cada ingreso costaba entre 0,6 y 1 segundo de CPU), quién lo
  decidió y una fecha de revisión: al definir la máquina de producción, y a
  más tardar el 2027-06-01. No se toca código. El cambio en el archivo del
  hallazgo se hace en el bloque 2.
- **K5 — Plazos de corrección por nivel** (SDN, 2026-12-01): **Crítico 7
  días, Alto 30, Medio 90, Bajo sin plazo**. Code recomendaba plazos más
  cortos (48 horas para un Crítico); SDN eligió los holgados. El plazo corre
  desde que el hallazgo se clasifica. Si vence, avisa en la solapa Seguridad
  y por Telegram; no bloquea nada por sí solo. Lo que no se llegue a corregir
  se acepta con motivo y vencimiento, como ya dice el método.
- **K4 — Ejes nuevos PER y CAD** (SDN, 2026-12-01): **sí, los dos**.
  Perímetro y Cadena de suministro pasan a ser ejes propios, con sus diez
  tests cada uno; el kit queda con once ejes. INF-01, INF-04 e INF-05 se
  conservan y apuntan a los tests que los detallan.
- **K1, primera parte — Qué significa XSSK** (SDN, 2026-12-01): **XSanders
  Security Kit**, el mismo nombre de siempre. Cambia solo la sigla: XS + SK,
  como las otras piezas de la suite (XSD, XSII, XS TIK).
- **K1, segunda parte — Hasta dónde llega el renombre** (SDN, 2026-12-01):
  **solo hacia adelante**. SDN pidió lo más rápido y de menor riesgo, porque
  el nombre no es importante. Lo nuevo nace XSSK (este plan, el repositorio
  privado de hallazgos, los documentos y los textos que se escriban de acá en
  más). Lo que existe no se renombra: la carpeta `xsk/`, sus imports, la
  skill `xsk`, los tests, la variable del `.env` y los textos ya escritos
  quedan como están. No se toca código de la app por el nombre.
- **K3 — Dónde se corre lo destructivo** (SDN, 2026-12-01): **en dos
  lugares, según el test, y nunca en Pruebas ni en la Demo**. Lo que rompe
  datos o prueba lógica (fuerza bruta de ingresos, escrituras) corre en
  local, con Docker, sobre la demo y los lotes. La carga y lo que necesita la
  infraestructura real corren en un servicio de Render descartable, con su
  base, que se crea para la corrida y se borra al terminar. `configuracion.md`
  deja de listar a Pruebas como entorno destructivo en el bloque 1.
- **K2 — Dónde vive el registro de hallazgos abiertos** (SDN, 2026-12-01):
  **en un repositorio privado aparte**. Ahí van los hallazgos abiertos, con
  sus pasos para reproducirlos, y las corridas. En este repositorio queda una
  ficha mínima por hallazgo (número, eje, estado, probabilidad y daño), que
  es lo que necesita la solapa Seguridad; el detalle vuelve acá cuando el
  hallazgo queda verificado. Lo ya publicado sigue en el historial de git:
  la decisión rige de acá en adelante y para los que siguen abiertos. El
  repositorio se crea en el bloque 2; hasta entonces las notas van en
  `xssk-trabajo/`, fuera de git.
- **K7 — Por dónde se arranca** (SDN, 2026-12-01): **urgentes y kit en
  paralelo**. Los bloques 1 y 2 corren a la vez: los urgentes no dependen del
  kit nuevo y varios se pueden empezar sin red. Se decidió con los seis
  puntos ya confirmados en el código y lo de red todavía sin comprobar: eso
  puede cambiar la gravedad de alguno, no la lista.
- **K6 — Cómo corre Code lo dinámico y lo de configuración** (SDN,
  2026-12-01): **desde una sesión de Code en la PC de SDN**, que tiene
  acceso a todo (Pruebas y Demo por la red, las claves del `.env`, `gh`
  autenticado). La ejecución espera a esa sesión; no se abre la red de las
  sesiones en la nube. Esa sesión empieza por comprobar, en solo lectura,
  lo que esta evaluación no pudo comprobar. Queda por definir, en el
  bloque 6, desde dónde corre la vigilancia diaria.
  **Nota del 2026-12-01**: la sesión siguiente tampoco corrió en la PC (era
  otra sesión en la nube). Hizo lo que se puede hacer desde ahí (sección
  1.1) y no abrió la red. La carpeta del proyecto en la PC figura en Remote
  Control, pero la PC no la ofrece a las sesiones en la nube: lo de red se
  hace abriendo Code en la PC.
