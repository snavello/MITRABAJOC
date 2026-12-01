# XSSK — pistas de la investigación externa (2026-12-01)

**Qué es esto.** Lo que devolvieron cuatro búsquedas en la web, hechas por
agentes desde una sesión de Code en la nube, sobre lo publicado entre
mediados de septiembre y el 1 de diciembre de 2026. Acompaña a
`PLAN_XSSK.md`.

**Qué NO es.** No es una fuente. Esa sesión no pudo abrir las páginas
oficiales (OWASP, NIST, python.org, postgresql.org, Cloudflare, Render): todo
salió de resúmenes de búsqueda y de sitios secundarios. Varios
identificadores tienen formas raras y varias fechas no coinciden entre
fuentes. **Cada pista se confirma en la fuente primaria antes de volverse un
test o un hallazgo**; la que no se confirma, se descarta. Lo marcado
"medido" sí se comprobó en el repositorio.

## 1. Stack

| Pista | Dónde confirmarla |
|---|---|
| CPython: releases de seguridad 3.12.13 (marzo 2026) y 3.12.14 (agosto 2026; `expat`, `ssl`, `xml`). La rama 3.12 recibe solo parches de seguridad hasta octubre de 2028. El proyecto fija 3.12.8 | python.org/downloads, blog.python.org |
| Starlette: GHSA-86qp-5c8j-p5mr / CVE-2026-48710 ("BadHost": direcciones armadas con el encabezado `Host` sin validar, afecta a menores que 1.0.1); GHSA-x746-7m8f-x49c / CVE-2026-48817 (menores que 1.1.0); CVE-2026-48818 (`StaticFiles` y rutas UNC, solo Windows); CVE-2026-54283 (límites de `request.form()`). **Medido**: `pip-audit` lista PYSEC-2026-161, -248, -249, -1941, -1942, -2280 y -2281 sobre la 0.41.3, corregidos hasta la 1.3.1 | osv.dev, github.com/advisories, x41-dsec.de/lab/advisories/x41-2026-002-starlette |
| FastAPI 0.115.5 limita Starlette a menores que 0.42: corregir Starlette obliga a subir FastAPI. Falta saber qué FastAPI admite Starlette 1.3.1 o superior | changelog de FastAPI |
| PostgreSQL: release de seguridad del 2026-11-12 (16.16; CVE-2026-6460 y otros, CVSS 8.8, con usuario autenticado); se menciona que cambia la ABI de las extensiones (pgvector) | postgresql.org/support/security |
| Pillow: lote de octubre de 2026 corregido en la 13.0.0, con un desborde en el decodificador JPEG y otro en EPS/Ghostscript. **Medido**: `pip-audit` sobre la 12.3.0 | osv.dev, notas de la release 13.0.0 |
| pypdf: denegaciones de servicio por PDF malicioso corregidas entre 6.20.0 y 6.21.4. **Medido**: `pip-audit` sobre la 6.16.1 | osv.dev |
| cryptography: avisos por el OpenSSL embebido, corregidos en 48.0.1 | osv.dev (GHSA-537c-gmf6-5ccf) |
| python-multipart 0.0.32 y anthropic 0.120.2: posteriores a las versiones con aviso | osv.dev |
| PDFium, poppler, libpng: CVE de memoria de 2026 sin mapear a las versiones en uso | rastreadores de cada proyecto |
| Ghostscript: un aviso atribuido a Render ("Upload2Shell", 2026-11-25), visto solo en una fuente secundaria | render.com/changelog, status de Render |
| Sin novedades encontradas: FastAPI, Uvicorn, Jinja2, SQLAlchemy, psycopg, Alembic, httpx, sentry-sdk, pywebpush, onnxruntime, python-dotenv, Chart.js, Leaflet, vis-network, Preact, htm, jsQR | es ausencia en los resultados, no ausencia confirmada |

## 2. Cadena de suministro y desarrollo con agentes

| Pista | Dónde confirmarla |
|---|---|
| "wfx-loot" (noviembre 2026): miles de cuentas de GitHub tomadas con tokens robados abrieron PR de sondeo en decenas de miles de repos y robaron secretos del CI; borraban los registros de las corridas | ox.security/blog (wfx-loot), blog de GitHub |
| "GhostAction" (octubre 2026): workflows maliciosos agregados con cuentas de mantenedores robadas | gbhackers.com/ghostaction-supply-chain |
| PyPI: LiteLLM comprometido de nuevo (octubre 2026); `agent-framework` 1.26.1 y 1.26.2 con robo de credenciales (2026-11-17). Los SDK de IA son blanco recurrente | blog.pypi.org, orca.security |
| GitHub bloquearía por defecto `pull_request_target` en repos públicos desde el 2026-12-02; `actions/checkout` v7 ya no trae código de forks en disparadores no confiables; política de fijado por SHA | github.blog/changelog |
| Práctica de referencia: "cooldown" (uv `exclude-newer`, pip `--uploaded-prior-to`), instalación con hashes, lockfile | docs de uv y de pip, cooldowns.dev |
| La procedencia firmada de un paquete no prueba que sea bueno: "ChainDrop" (agosto 2026) salió por el CI legítimo | microsoft.com/security/blog (2026-08-04) |
| Agentes de código: archivos `.git/config` maliciosos que hacen ejecutar comandos (septiembre 2026; corregido en Claude Code 2.1.196); "TrustFall" (mayo 2026): aceptar la confianza de una carpeta arranca sus servidores MCP; skills maliciosas en mercados sin revisión | avisos de Anthropic, NVD |
| SBOM: "2026 Minimum Elements for an SBOM" (CISA y socios, 2026-07-29) | cisa.gov |
| Un PaaS (Railway, 2026-10-21) informó el descifrado de variables de entorno de sus clientes y recomendó rotar todo | blog.railway.com |

## 3. Perímetro y terceros

| Pista | Dónde confirmarla |
|---|---|
| Render permite desactivar el subdominio `onrender.com` cuando el servicio tiene dominio propio; las reglas de IP entrante serían solo del plan Enterprise | render.com/docs/custom-domains, render.com/docs/inbound-ip-rules |
| Render: claves de API de alcance fino disponibles desde noviembre de 2026 | render.com/changelog |
| Cloudflare: la IP del visitante confiable es `CF-Connecting-IP`, y solo si el origen no acepta pedidos directos; Authenticated Origin Pulls como forma de cerrar el origen | developers.cloudflare.com (http-request-headers, authenticated-origin-pull) |
| Cloudflare, plan gratuito: reglas gestionadas básicas, una sola regla de límite de pedidos, pocas reglas personalizadas | developers.cloudflare.com/waf |
| Cloudflare: varios incidentes en octubre de 2026 y releases de emergencia del WAF | cloudflarestatus.com, developers.cloudflare.com/changelog |
| Anthropic: una versión nueva de la API (2026-10-21) rechaza `temperature`, `top_p` y `top_k`; retiro de `claude-sonnet-4-5` (2026-11-30); Opus 4.5 deprecado | platform.claude.com/docs (model-deprecations, release-notes) |
| Certificados TLS: máximo 200 días desde 2026-03-15, 100 desde 2027-03-15, 47 desde 2029-03-15 | cabforum.org |
| Sentry, Resend, Google Identity, MercadoPago, Telegram: nada encontrado, con poca cobertura | páginas de estado y de seguridad de cada uno |

## 4. Estándares, IA y ley

| Pista | Dónde confirmarla |
|---|---|
| OWASP Top 10:2025: A01 Broken Access Control (absorbe SSRF), A02 Security Misconfiguration, A03 Software Supply Chain Failures (nueva), A04 Cryptographic Failures, A05 Injection, A06 Insecure Design, A07 Authentication Failures, A08 Software or Data Integrity Failures, A09 Security Logging & Alerting Failures, A10 Mishandling of Exceptional Conditions (nueva). El orden de A05 y A06 quedó sin confirmar | owasp.org/Top10/2025 |
| OWASP ASVS 5.0.0 (2025-05-30): 17 capítulos, numeración nueva, con documento de mapeo desde 4.0.3 | github.com/OWASP/ASVS |
| OWASP Top 10 for LLM Applications, edición 2026 (agosto 2026): inyección también por imagen, audio y video; "Excessive Agency" y "Unbounded Consumption" suben; exfiltración por imágenes Markdown. El orden salió de un agregador | genai.owasp.org |
| OWASP Top 10 for Agentic Applications (2025-12-09), ASI01 a ASI10 | genai.owasp.org |
| OWASP Password Storage Cheat Sheet: Argon2id primero; PBKDF2-HMAC-SHA256 con 600.000 vueltas | cheatsheetseries.owasp.org |
| NIST SP 800-63-4 (2025-07-31): sin reglas de composición, lista de claves filtradas, sin rotación periódica | csrc.nist.gov/pubs/sp/800/63/4/final |
| CWE Top 25 de 2025 (2025-12-11): XSS, inyección SQL y CSRF arriba | cwe.mitre.org/top25 |
| Guía conjunta "Careful Adoption of Agentic AI Services" (CISA, NSA y agencias de Australia, Canadá, Nueva Zelanda y Reino Unido, 2026): defensas por capas contra la inyección de prompt | cyber.gov.au, ncsc.gov.uk |
| Herramientas para atacar aplicaciones con LLM: garak, promptfoo, PyRIT | repositorio de cada una |
| El volumen de CVE se multiplicó en 2026, en parte por descubrimiento asistido por IA. Las cifras vienen de blogs y de un artículo que no se abrió | cve.org, NVD |
| Explotación activa en noviembre de 2026 (catálogo KEV): ejecución remota, inyección de código, carga de archivos y SSRF dominan | cisa.gov/known-exploited-vulnerabilities-catalog |
| Argentina: la Ley 25.326 sigue vigente; proyectos de reforma en comisión (entre ellos 3397-D-2026 y 1751-D-2026) | hcdn.gob.ar, argentina.gob.ar/aaip |
| AAIP: guía de transparencia y protección de datos personales para una IA responsable (julio 2026), orientativa; la Res. 180/2025 derogó la Disp. 24/2010 y la Res. 228/2023 | argentina.gob.ar/aaip |
| Estándares Iberoamericanos sobre datos personales en sistemas de IA (noviembre 2026), no vinculantes | redipd.org |
| Régimen argentino de notificación de incidentes y de registro de bases: no se pudo confirmar | argentina.gob.ar/aaip |
