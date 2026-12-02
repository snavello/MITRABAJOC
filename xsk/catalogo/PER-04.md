---
id: PER-04
eje: PER
titulo: Reglas gestionadas del WAF activas y reglas propias en ingresos, registro y rutas que gastan IA
tipo: configuracion
herramienta: API de Cloudflare (lectura)
entorno: demo
destructivo: no
owasp: A02:2025
asvs: V2.4.1
cwe: CWE-693
activo: V14, V4, V6
salida: si
---

## Objetivo

Que el WAF no esté solo «prendido» sino configurado: reglas gestionadas activas y reglas propias para los lugares donde un atacante obtiene más rendimiento: los ingresos, el registro, la recuperación de clave y las rutas que le cuestan dinero a la plataforma por cada pedido (lectura de documentos con IA, consultas al convenio, asistentes).

## Cómo se corre

1. Por API de Cloudflare, los endpoints que listan los conjuntos de reglas de la zona (rulesets) por fase: reglas gestionadas, reglas personalizadas y reglas de límite. Guardar el listado como evidencia.
2. Confirmar qué conjunto gestionado está activo y en qué acción. La documentación de Cloudflare confirma que el plan gratuito incluye el «Free Managed Ruleset», cinco reglas personalizadas sin expresiones regulares y una regla de límite de pedidos; verificar en la documentación vigente del proveedor si algo cambió.
3. Confirmar la fecha del último cambio del conjunto gestionado y revisar el registro de cambios del WAF de Cloudflare: hubo lanzamientos de emergencia en octubre y noviembre de 2026, y el test debe dejar constancia de que el conjunto está al día.
4. Mapear cada ruta sensible (ingresos de los cuatro roles, registro, recuperación de clave, rutas que invocan IA, webhooks) contra las reglas propias: debe haber desafío o bloqueo para patrones evidentes y excepciones explícitas para los webhooks de terceros con firma.
5. Revisar los eventos del WAF de los últimos días (el endpoint de analítica de eventos de seguridad): ver que dispararon reglas y que no bloquean al tráfico legítimo.

## Resultado esperado

`paso` si hay un conjunto gestionado activo y al día, y al menos las rutas sensibles tienen una regla propia o un desafío, sin bloquear webhooks ni el chequeo de salud. Un conjunto en modo registro sin que se haya decidido, rutas de IA sin cobertura o excepciones sin dueño abren hallazgo.

## Notas

Cinco reglas personalizadas obligan a elegir: el test registra qué se priorizó y por qué. No lanza ataques ni pruebas de evasión: eso, si se hiciera, sería destructivo y va en el entorno descartable. Complementa a PER-05 (límite de pedidos).
