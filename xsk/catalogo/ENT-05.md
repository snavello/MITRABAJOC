---
id: ENT-05
eje: ENT
titulo: SSRF en todo lo que sale a buscar una dirección
tipo: dinamico
herramienta: httpx desde Code + servidor de escucha local + revisión de código
entorno: local
destructivo: si
owasp: A01:2025
asvs: V1.3.6
cwe: CWE-918
activo: V8, V4, V5
---

## Objetivo

Que ninguna función del servidor que abre una conexión saliente pueda ser llevada
a hablar con algo que no debe: la red interna, la dirección de metadatos del
proveedor, el propio servidor o servicios de la base. Cubre cada punto en que una
dirección, un nombre de host o una URL llega al servidor desde afuera, directamente
o por un dato guardado antes (enlaces, avisos, webhooks de configuración, imágenes
remotas, geocodificación).

## Cómo se corre

1. Inventariar toda llamada saliente del código: `httpx`, `requests`, `urllib`,
   `aiohttp`, clientes de proveedores, descargas de imágenes o de documentos. Para
   cada una, anotar si la dirección es fija, se arma con un dato del usuario o se
   lee de la base.
2. Para las que no son fijas, verificar que existe una lista de dominios y protocolos
   permitidos, que se resuelve el nombre y se valida la IP resultante (no privada,
   no de loopback, no de enlace local, no de metadatos) y que se conecta a esa misma
   IP para evitar el cambio entre validación y uso.
3. Verificar que las redirecciones no se siguen, o que se revalidan una por una.
4. Con la app local y un servidor de escucha propio, enviar a cada punto direcciones de
   cada clase: loopback (nombre, IPv4 e IPv6), la dirección de metadatos del proveedor de
   nube, un nombre que resuelva a una IP privada, una IP escrita en decimal u octal,
   esquemas que no son web (archivo, gopher), una URL con credenciales incrustadas y un
   dominio propio que redirija a una IP interna.
5. Registrar si el servidor de escucha recibió algún pedido y qué devolvió la app
   (el contenido, un error distinto o un tiempo distinto también filtran información).

## Resultado esperado

`paso` si todo destino no permitido se rechaza antes de abrir la conexión y el
servidor de escucha no recibe nada. Cualquier pedido recibido o respuesta con
contenido del destino interno abre hallazgo.

## Notas

Escribe en la base local los datos hostiles, por eso es destructivo y solo local. No
prueba la configuración de red del hosting (PER) ni lo que cada proveedor haga con
un pedido propio. Un destino que la lista permite pero que el proveedor reenvía
queda fuera.
