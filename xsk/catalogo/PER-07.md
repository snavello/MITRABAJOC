---
id: PER-07
eje: PER
titulo: DNS: DNSSEC, CAA y ningún registro huérfano
tipo: configuracion
herramienta: dig + API de Cloudflare (lectura)
entorno: demo
destructivo: no
owasp: A02:2025
asvs: V12.2.2
cwe: CWE-923
activo: V14
---

## Objetivo

Que el DNS del dominio no permita suplantación ni toma de subdominio: DNSSEC firmado y validable, un registro CAA que restrinja quién puede emitir certificados, y ningún registro (CNAME, A) que apunte a un recurso que ya no existe y que otro pueda reclamar.

## Cómo se corre

1. `dig +dnssec <dominio> A` y `dig <dominio> DS`: la respuesta debe traer `ad` en el resolvedor validante y el DS debe estar publicado en el registro del TLD. Si la zona está en Cloudflare, el estado de DNSSEC se lee por el endpoint de configuración de DNSSEC de la zona.
2. `dig <dominio> CAA`: debe limitar a las autoridades que se usan realmente (la del perímetro y la del hosting) y, si corresponde, tener `iodef`.
3. Listar por API de Cloudflare todos los registros de la zona (el endpoint que lista los registros DNS). Para cada uno de los CNAME y A que apuntan a un servicio externo, resolver y comprobar que el destino responde y es nuestro (`curl -sI`).
4. Revisar subdominios que apuntaban a servicios dados de baja: entornos viejos, pruebas, páginas de estado, herramientas de terceros. Un destino que devuelve el error típico de «recurso inexistente» es una toma de subdominio posible.
5. Verificar que los registros que apuntan al origen del hosting están en modo proxy (naranja) salvo los que deben ser DNS solamente (correo).
6. Comparar con `dig @1.1.1.1` y `dig @8.8.8.8` que ambas vistas coinciden.

## Resultado esperado

`paso` si DNSSEC está activo con el DS publicado, CAA existe y está acotado, y no hay ningún registro huérfano ni apuntando a un recurso reclamable. Cualquier registro huérfano, un DS sin firmar o la ausencia de CAA abren hallazgo.

## Notas

El requisito de ASVS más cercano es el de certificados confiables (V12.2.2): el estándar no trata DNS de forma directa. No prueba la seguridad de la cuenta del registrador (PER-09) ni el transporte de DNS entre resolvedores.
