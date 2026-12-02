---
id: PER-10
eje: PER
titulo: La app solo acepta sus dominios y no arma direcciones con el encabezado Host
tipo: dinamico
herramienta: curl + revisión de código
entorno: pruebas
destructivo: no
owasp: A01:2025
asvs: V4.1.3
cwe: CWE-644
activo: V6, V3, V14
---

## Objetivo

Que la aplicación rechace pedidos con un `Host` que no es el suyo y que nunca use el encabezado `Host` (ni `X-Forwarded-Host`) para armar enlaces: el de recuperación de clave, los avisos por mail, la dirección de retorno de Google y de MercadoPago, las URL de los QR. Una dirección armada con un valor que escribe el atacante permite envenenar mails y robar códigos.

## Cómo se corre

1. `curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: ejemplo-ajeno.test' https://<dominio>/healthz` y contra la dirección directa del servicio si PER-01 la encuentra alcanzable: la app no debe servir contenido ni reflejar ese valor. El resultado depende de si la validación vive en el borde o en la app: verificar ambos.
2. Repetir con `X-Forwarded-Host: ejemplo-ajeno.test` y con `Host: <dominio>:1234` y mayúsculas mezcladas.
3. En el código, buscar los lugares que arman una URL absoluta (mails, redirecciones, retorno de OAuth, `back_url` del cobro, QR) y confirmar que usan una constante o una variable de configuración de la URL base del entorno, no `request.url` ni el `Host`. Los frameworks web publicaron avisos por `Host` sin validar que contaminan la URL del pedido: verificar en la documentación vigente del framework qué versión los corrige.
4. Comprobar que existe una lista de hosts de confianza (middleware de hosts permitidos o validación equivalente) y que incluye solo los dominios del entorno.
5. En el entorno local, con el canal de mail reemplazado por uno que guarde lo que envía, pedir la recuperación de clave de una cuenta de prueba con un `Host` alterado y revisar que el enlace del mensaje lleve el dominio configurado.

## Resultado esperado

`paso` si un `Host` ajeno recibe un rechazo (400 o similar) o al menos nada que lo refleje, y toda dirección absoluta sale de la configuración. Un enlace construido con un valor del pedido, o una respuesta que lo refleja, abre hallazgo.

## Notas

El paso 5 escribe en la base local: se hace solo ahí, con una cuenta de prueba. No prueba el comportamiento de cada proxy intermedio con cabeceras duplicadas. El requisito de ASVS elegido (V4.1.3, cabeceras que pone un intermediario y el usuario no puede pisar) es el más cercano: ASVS no trata el encabezado `Host` de forma literal. Contra el servicio directo solo tiene sentido si ese camino existe (PER-01).
