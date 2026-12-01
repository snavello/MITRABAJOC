---
id: PER-01
eje: PER
titulo: No se puede entrar al origen salteando el perímetro
tipo: dinamico
herramienta: curl + API de Cloudflare + API de Render
entorno: pruebas
destructivo: no
owasp: A02:2025
asvs: V13.2.1
cwe: CWE-923
activo: V14, V4
salida: si
---

## Objetivo

Que todo pedido a la aplicación pase por el perímetro. Si la dirección del servicio en el hosting (el subdominio propio del proveedor) o su IP responden directamente, las reglas del WAF, el límite de pedidos y la protección anti-DDoS del borde no valen nada: un atacante las esquiva yendo al origen.

## Cómo se corre

1. Obtener del hosting (API de Render, el endpoint que lista los servicios y sus detalles) la dirección por defecto del servicio y la política del subdominio propio del proveedor. La documentación de Render confirma que, con al menos un dominio propio, ese subdominio se puede desactivar y después responde 404.
2. `curl -sI https://<subdominio-del-proveedor>/healthz` y `curl -sI https://<subdominio-del-proveedor>/`. Anotar código y cabeceras.
3. `curl -sI https://<dominio-propio>/healthz` y comparar: el dominio propio debe traer las cabeceras del perímetro (por ejemplo `server` y `cf-ray` de Cloudflare); el camino directo no debe responder con la aplicación.
4. `dig +short <dominio-propio>` y `dig +short <subdominio-del-proveedor>`: confirmar que lo público apunta al perímetro y qué IP resuelve el origen.
5. Para el candado de origen, Cloudflare documenta cuatro mecanismos: Authenticated Origin Pulls (todos los planes), lista de IP de Cloudflare, Tunnel y una cabecera secreta. Consultar por API de Cloudflare qué zona tiene activo cuál. Las reglas de IP entrante de Render para servicios dependen del plan (verificar en la documentación vigente del proveedor); para Postgres, las reglas de IP entrante están en todos los planes.
6. Probar con `curl -sI --resolve <dominio-propio>:443:<IP-del-origen> https://<dominio-propio>/healthz` si la IP del origen es conocida: no debe contestar la aplicación.

## Resultado esperado

`paso` si el subdominio del proveedor está desactivado (404) o exige un secreto que el perímetro agrega, y la IP del origen no contesta la aplicación a quien no viene por el perímetro. Si alguno de los dos caminos directos devuelve la aplicación, se abre hallazgo. `/healthz` debe seguir accesible para el chequeo de salud del hosting.

## Notas

Qué hace el borde de Render con una cabecera secreta que agregue el perímetro no está documentado por el proveedor: si se elige ese mecanismo, verificar en la documentación vigente. No prueba que el candado resista a quien conoce el secreto. El requisito de ASVS elegido (V13.2.1, autenticación entre componentes con certificados o credenciales de corta vida) es el más cercano: ASVS no trata el perímetro delante del origen de forma directa. El requisito de ASVS elegido (V13.2.1, autenticación entre componentes con certificados o credenciales de corta vida) es el más cercano: ASVS no trata el perímetro delante del origen de forma directa. El requisito de ASVS elegido (V13.2.1, autenticación entre componentes con certificados o credenciales de corta vida) es el más cercano: ASVS no trata el perímetro delante del origen de forma directa. Un ensayo que apague el candado para ver el efecto es un cambio de configuración y corresponde a un test destructivo en el entorno descartable.
