---
id: PER-03
eje: PER
titulo: TLS estricto de punta a punta, HSTS, versión mínima y cookies Secure en todo entorno con HTTPS
tipo: dinamico
herramienta: openssl s_client + curl + API de Cloudflare
entorno: pruebas
destructivo: no
owasp: A04:2025
asvs: V12.2.1
cwe: CWE-319
activo: V14, V6, V1
---

## Objetivo

Que el tráfico entre el visitante, el perímetro y el origen viaje cifrado, sin degradación a HTTP, con las versiones de TLS actuales, HSTS con vigencia larga y cookies de sesión marcadas `Secure`. Cubre el tramo del perímetro al origen, que con un modo de TLS flojo puede quedar en claro o sin validar certificado.

## Cómo se corre

1. Por API de Cloudflare, el endpoint que lee la configuración de la zona: modo de TLS (debe ser el estricto, que valida el certificado del origen), versión mínima de TLS, «Always Use HTTPS», HSTS y reescritura automática. Registrar los valores.
2. `curl -sI http://<dominio>/` debe redirigir a `https://` sin servir contenido.
3. `curl -sI https://<dominio>/` y revisar `strict-transport-security` (vigencia de al menos un año, `includeSubDomains` donde corresponda). Repetir en `/admin`, `/plataforma` y `/ingresar`.
4. `openssl s_client -connect <dominio>:443 -tls1_1` y `-tls1_2`, `-tls1_3`: TLS 1.0 y 1.1 deben fallar; 1.2 y 1.3 deben funcionar, con 1.3 preferido.
5. `openssl s_client -connect <dominio>:443 -servername <dominio> | openssl x509 -noout -dates -issuer`: certificado confiable y no vencido. Contrastar la vida del certificado con el máximo vigente según los Baseline Requirements del CA/Browser Forum (200 días desde 2026-03-15, 100 desde 2027-03-15).
6. En cada respuesta que fije una cookie de sesión (el ingreso con una cuenta sintética de la demo es el único pedido que no es de lectura; después, solo `curl -sI` con la cookie obtenida), verificar `Secure`, `HttpOnly` y `SameSite`.
7. Comprobar que el entorno sin HTTPS (local) es el único donde la cookie no lleva `Secure`.

## Resultado esperado

`paso` si HTTP redirige, hay HSTS de al menos un año, la versión mínima es 1.2, el tramo al origen valida certificado y toda cookie de sesión de un entorno con HTTPS trae `Secure`. Un modo de TLS que no valida el origen, una versión vieja habilitada o una cookie sin `Secure` abren hallazgo.

## Notas

No prueba la lista de cifrados en detalle (para eso, sslyze o testssl.sh, solo lectura) ni la precarga de HSTS en la lista de los navegadores. La validez del certificado del origen depende de lo que emita el hosting: verificar en la documentación vigente del proveedor.
