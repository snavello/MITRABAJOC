# XSSK — las pistas externas, contra la fuente primaria (2026-12-01)

**Qué es esto.** El resultado de contrastar cada pista de
`2026-12-01-xssk-pistas-externas.md` con la página o la API oficial. Lo
hicieron cuatro agentes desde una sesión de Code en la nube que, a diferencia
de la anterior, sí pudo abrir las fuentes (OSV, PyPI, python.org,
postgresql.org, la documentación de Render, Cloudflare, Anthropic, OWASP,
NIST, GitHub). Code volvió a mirar por su cuenta las citas de las que depende
alguna decisión.

**Regla.** Una pista queda CONFIRMADA solo si el dato se vio escrito en la
fuente primaria. Si la fuente dice otra cosa, CORREGIDA, con el dato bueno. Si
el dato no aparece, DESCARTADA: no pasa al plan. Si la fuente no se pudo
abrir, SIN COMPROBAR.

Este archivo habla de lo que pasó afuera. Qué le toca al sistema no está acá
(`PLAN_XSSK.md`, K2).

## 1. Stack

| Pista | Estado | Lo que dice la fuente | Fuente |
|---|---|---|---|
| CPython: 3.12.13 y 3.12.14 son los parches de seguridad de la rama | CORREGIDA | Existen además 3.12.15 (2026-09-30, arreglos de `ssl` y Expat) y **3.12.16** (2026-10-25), que es la última. La rama 3.12 recibe solo seguridad hasta 2028-10 | python.org/downloads/release/python-31216, devguide.python.org/versions |
| Starlette: avisos sobre la 0.41.3 | CONFIRMADA | Los 7 PYSEC y sus alias existen en OSV. CVE-2026-48710 (`Host` sin validar contamina `request.url.path`), corregido en 1.0.1; CVE-2026-54282 (`request.url.hostname`), en 1.3.0; CVE-2026-54283 (límites de `request.form()`), en 1.3.1. CVE-2026-48817 no es sobre `Host` (despacho de métodos en `HTTPEndpoint`); CVE-2026-48818 es solo de Windows; PYSEC-2026-1941 y -1942 son CVE de 2025 | api.osv.dev/v1/vulns/GHSA-86qp-5c8j-p5mr y los demás |
| FastAPI 0.115.5 limita Starlette a menores que 0.42 | CONFIRMADA | `starlette<0.42.0,>=0.40.0`. La primera FastAPI que admite Starlette 1.x es **0.133.0** (`starlette>=0.40.0`); la última, 0.165.0, pide `>=1.6.0`. Última Starlette: 1.10.0 | pypi.org/pypi/fastapi/&lt;versión&gt;/json |
| PostgreSQL 16.16 del 2026-11-12, con cambio para las extensiones | CONFIRMADA | «Release date: 2026-11-12». Corrige 43 CVE, varios con CVSS 8.8 y usuario autenticado. «For full protection, this change requires rebuilding C-language extensions» | postgresql.org/docs/release/16.16, postgresql.org/support/security |
| Pillow: lote corregido en 13.0.0 | CONFIRMADA | 13.0.0 se publicó el 2026-10-16. JPEG: CVE-2026-112403, «Heap buffer overflow in ImagingJpegDecode», se llega por `draft()` y `thumbnail()`. EPS: CVE-2026-112900 (inyección de argumentos al llamar a Ghostscript) y CVE-2026-112899 | api.osv.dev/v1/vulns/GHSA-8g5g-8vmr-9782, GHSA-w889-685w-c8fh |
| pypdf: correcciones entre 6.20.0 y 6.21.4 | CORREGIDA | Empiezan en **6.17.0** y llegan a 6.21.4. Última: 7.2.0 | OSV, consulta por paquete y versión |
| cryptography: avisos corregidos en 48.0.1 | CONFIRMADA | GHSA-537c-gmf6-5ccf, «Vulnerable OpenSSL included in cryptography wheels». La 48.0.1 tiene a su vez avisos corregidos en 49.0.0 y 50.0.0 | api.osv.dev/v1/vulns/GHSA-537c-gmf6-5ccf |
| python-multipart 0.0.32 y anthropic 0.120.2, posteriores a las versiones con aviso | CONFIRMADA | 0 avisos en OSV para las dos. De `anthropic` no hay avisos en ninguna versión probada | OSV |
| PDFium, poppler, libpng: CVE de 2026 sin mapear | SIN COMPROBAR | NVD lista CVE de PDFium y de poppler en el período; no se pudo saber a qué versión embebida o del sistema le tocan | services.nvd.nist.gov |
| Ghostscript «Upload2Shell» atribuido a Render | DESCARTADA | No figura en el changelog, la página de seguridad ni el historial de estado de Render; NVD no lo conoce | render.com/changelog, status.render.com/history |
| Sin novedades en el resto del stack | CONFIRMADA en parte | OSV da 0 avisos para todos los paquetes Python fijados salvo Starlette, pypdf y Pillow. El JavaScript vendoreado no se consultó | OSV `querybatch` |

## 2. Cadena de suministro y desarrollo con agentes

| Pista | Estado | Lo que dice la fuente | Fuente |
|---|---|---|---|
| «wfx-loot»: cuentas de GitHub tomadas que roban secretos del CI | CORREGIDA | La campaña se llama **wfx** («WFX Phantom»); `wfx-loot-…` es el nombre de un artefacto. Activa desde el 2026-11-10: PR de sondeo masivos, borra la corrida y sus registros | endorlabs.com, stepsecurity.io (2026-11-12) |
| «GhostAction» (octubre 2026) | CORREGIDA | Nació en septiembre de 2025; lo de octubre de 2026 es una oleada nueva («GhostAction is back again», 2026-10-06) | blog.gitguardian.com |
| PyPI: LiteLLM y `agent-framework` con versiones maliciosas | CONFIRMADA | MAL-2026-2144 (litellm 1.107.0, 2026-10-21) y MAL-2026-20101 (agent-framework 1.26.1 y 1.26.2, 2026-11-17), las dos con robo de credenciales. El proyecto no depende de ninguna | api.osv.dev |
| GitHub bloquea `pull_request_target` por defecto el 2026-12-02; `checkout` v7; fijado por SHA | CONFIRMADA en parte | La política por defecto se aplica el 2026-12-02 **solo a repositorios públicos**. `actions/checkout` v7.0.0: «Block checking out fork PR for pull_request_target and workflow_run». Una política general de fijado por SHA no se vio escrita | docs.github.com (securely-using-pull_request_target), CHANGELOG de actions/checkout |
| «Cooldown», hashes y lockfile como práctica | CONFIRMADA | pip: `--uploaded-prior-to`. uv: `exclude-newer` | pip.pypa.io, docs.astral.sh/uv |
| La procedencia firmada no prueba que un paquete sea bueno («ChainDrop») | CONFIRMADA | Publicado el 2026-08-04; es un gusano de npm: los paquetes «can carry valid provenance because the publication originates from a legitimate workflow identity» | microsoft.com/security/blog |
| Agentes de código: `.git/config` malicioso corregido en Claude Code 2.1.196; «TrustFall» | DESCARTADA la primera, CONFIRMADA la segunda | La nota de 2.1.196 no habla de `.git/config` y OSV no tiene ese aviso. «TrustFall» existe (2026-05-07), publicado por un proveedor, no por Anthropic | CHANGELOG de anthropics/claude-code, adversa.ai |
| SBOM: «2026 Minimum Elements» | CONFIRMADA | Boletín de CISA del 2026-07-29 | content.govdelivery.com (USDHSCISA) |
| Un PaaS informó el descifrado de variables de entorno | CONFIRMADA | Railway: acceso del 20 al 21 de octubre; «obtain and decrypt a subset of customer variables, for at most, 1.85% (~100,000) of workspaces»; recomendó rotar las claves. Informe final del 2026-11-10 | blog.railway.com |

## 3. Perímetro y terceros

| Pista | Estado | Lo que dice la fuente | Fuente |
|---|---|---|---|
| Render permite desactivar el subdominio `onrender.com`; reglas de IP entrante solo en Enterprise | CORREGIDA en parte | Lo primero, confirmado: «If your service has at least one custom domain, you can disable the service's default onrender.com subdomain» (por API, `serviceDetails.renderSubdomainPolicy`); después esa dirección da 404. Las reglas de IP entrante para servicios piden **Scale o Enterprise**; para Postgres están en todos los planes | render.com/docs/custom-domains, render.com/docs/inbound-ip-rules |
| Render: claves de API de alcance fino | CONFIRMADA | Disponibilidad general el 2026-11-18: las claves nuevas quedan atadas a un workspace y con permisos por recurso (lectura, escritura). Las anteriores conservan el acceso completo | render.com/changelog |
| Cloudflare: la IP confiable es `CF-Connecting-IP`; Authenticated Origin Pulls | CONFIRMADA | Si el pedido ya trae `X-Forwarded-For`, Cloudflare «will append the IP address of the HTTP proxy»: lo que mandó el cliente queda primero. Para cerrar el origen documenta Authenticated Origin Pulls (todos los planes), la lista de IP de Cloudflare, Tunnel y una cabecera secreta. Render no documenta qué hace su borde con esa cabecera | developers.cloudflare.com (http-headers, authenticated-origin-pull, protect-your-origin-server) |
| Cloudflare, plan gratuito | CONFIRMADA | Solo el «Free Managed Ruleset»; **una** regla de límite de pedidos (por IP, período de 10 segundos); 5 reglas personalizadas, sin expresiones regulares | developers.cloudflare.com/waf |
| Cloudflare: incidentes en octubre y releases de emergencia del WAF | CONFIRMADA en parte | Las releases de emergencia sí: siete en octubre y cuatro en noviembre. Los incidentes de octubre no se pudieron abrir | developers.cloudflare.com/waf/change-log |
| Anthropic: versión de la API que rechaza parámetros de muestreo; retiros | CONFIRMADA | La versión `2026-10-21` devuelve 400 con `temperature`, `top_p` o `top_k` en todos los modelos, «even at the parameter's default value». `claude-sonnet-4-5` se retiró el 2026-11-30. `claude-opus-4-5` está deprecado desde el 2026-11-23 y se retira el 2027-01-22 | platform.claude.com/docs (migration-2026-10-21, model-deprecations) |
| Vida máxima de los certificados TLS | CONFIRMADA | 200 días desde 2026-03-15, 100 desde 2027-03-15, 47 desde 2029-03-15 | cabforum.org, Baseline Requirements §6.3.2 |
| Sentry, Resend, Google, MercadoPago, Telegram: nada encontrado | CORREGIDA | Sentry y Resend publican incidentes en el período. De los otros tres no se pudo leer el historial | status.sentry.io, resend-status.com |

## 4. Estándares, IA y ley

| Pista | Estado | Lo que dice la fuente | Fuente |
|---|---|---|---|
| OWASP Top 10:2025 | CONFIRMADA | A01 Broken Access Control (absorbe SSRF), A02 Security Misconfiguration, A03 Software Supply Chain Failures, A04 Cryptographic Failures, **A05 Injection, A06 Insecure Design**, A07 Authentication Failures, A08 Software or Data Integrity Failures, A09 Security Logging & Alerting Failures, A10 Mishandling of Exceptional Conditions | owasp.org/Top10/2025 |
| ASVS 5.0.0 | CONFIRMADA | Publicado el 30 de mayo de 2025; 17 capítulos (V1 a V17), unos 350 requisitos, ids como `V1.1.1`. Hay mapeo en los dos sentidos con 4.0.3 (`5.0/mappings/`) | github.com/OWASP/ASVS |
| Top 10 de aplicaciones con LLM, «edición 2026 (agosto)» | CORREGIDA | La edición 2026 existe, publicada el **2026-10-27**. LLM01 Prompt Injection, 02 Sensitive Information Disclosure, 03 Excessive Agency, 04 Supply Chain, 05 Data and Model Poisoning, 06 Unbounded Consumption, 07 Misinformation, 08 Hidden Context Exposure, 09 Vector and Embedding Weaknesses, 10 Improper Output Handling | genai.owasp.org |
| Top 10 de aplicaciones con agentes | CONFIRMADA | 2025-12-09. ASI01 Agent Goal Hijack, 02 Tool Misuse and Exploitation, 03 Identity and Privilege Abuse, 04 Agentic Supply Chain Vulnerabilities, 05 Unexpected Code Execution, 06 Memory & Context Poisoning, 07 Insecure Inter-Agent Communication, 08 Cascading Failures, 09 Human-Agent Trust Exploitation, 10 Rogue Agents | genai.owasp.org |
| Guía de OWASP para guardar claves | CONFIRMADA | Primero Argon2id. «PBKDF2-HMAC-SHA256: 600,000 iterations (recommended)» | cheatsheetseries.owasp.org |
| NIST SP 800-63B-4 | CONFIRMADA | Julio de 2025. «SHALL NOT impose other composition rules»; lista de claves comprometidas obligatoria; sin rotación periódica. Además: mínimo de 15 caracteres cuando la clave es el único factor | csrc.nist.gov, pages.nist.gov/800-63-4 |
| CWE Top 25 de 2025 | CONFIRMADA | XSS, inyección SQL y CSRF en los tres primeros lugares | cwe.mitre.org/top25 |
| Guía conjunta sobre IA con agentes | CONFIRMADA | «Careful Adoption of Agentic AI Services», publicada el 1 de mayo de 2026. La lista completa de organismos no se leyó en la fuente | ncsc.govt.nz, cyber.gc.ca |
| Herramientas para atacar aplicaciones con LLM | CONFIRMADA | garak, promptfoo y PyRIT existen y se describen así | repositorio de cada una |
| El volumen de CVE se multiplicó en 2026 | SIN COMPROBAR | No se pudo leer ninguna cifra oficial | cve.org, nvd.nist.gov |
| Explotación activa en noviembre (KEV) | CORREGIDA | 44 altas en noviembre de 2026. Dominan las fallas de **autenticación**, no la ejecución remota ni la carga de archivos | catálogo KEV de CISA (versión 2026.11.30) |
| Argentina: proyectos de reforma de la Ley 25.326 | SIN COMPROBAR | hcdn.gob.ar no se pudo abrir: no se sabe si los dos expedientes existen. La ley sigue siendo la base que cita la AAIP | — |
| AAIP: guía de IA de julio de 2026; la Res. 180/2025 | CORREGIDA | La guía es de **septiembre de 2024** («Guía para entidades públicas y privadas en materia de Transparencia y Protección de Datos Personales para una Inteligencia Artificial responsable»). La Res. 180/2025 existe, pero deroga normas del registro de documentos cuestionados, no reglas generales de datos personales | argentina.gob.ar/aaip |
| Estándares iberoamericanos sobre IA y datos personales | CONFIRMADA | Aprobados el 2026-11-12 | redipd.org |
| Notificación de incidentes y registro de bases | CONFIRMADA en parte | El registro de bases sigue vigente. No se halló una obligación de notificar incidentes a la AAIP: la Res. 47/2018 trae medidas «recomendadas» | argentina.gob.ar/aaip |

## Qué queda sin abrir

hcdn.gob.ar, cisa.gov, cyber.gov.au, blog.pypi.org y el historial de octubre
de cloudflarestatus.com. Las pistas que dependen de ellas siguen SIN
COMPROBAR y no pasan al plan.
