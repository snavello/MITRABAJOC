---
id: PER-06
eje: PER
titulo: Nada que dependa de una sesión se guarda en caché
tipo: dinamico
herramienta: curl (solo GET)
entorno: pruebas
destructivo: no
owasp: A01:2025
asvs: V14.2.2
cwe: CWE-524
activo: V1, V3, V6
---

## Objetivo

Que ni el perímetro ni el hosting guarden respuestas que dependan de la sesión de una persona (recibos, padrón, trámites, perfiles) y las entreguen a otra. Un valor de caché mal configurado en el borde es la forma clásica de filtrar datos entre usuarios sin que falle ninguna regla de la app.

## Cómo se corre

1. Listar por API de Cloudflare las reglas de caché de la zona (el endpoint de las reglas de la fase de caché) y la configuración de nivel de caché. No debe haber una regla que cachee todo (`Cache Everything`) sin excepciones para las rutas con sesión.
2. Con una sesión de una cuenta sintética de la demo para cada rol (el ingreso es el único pedido que no es de lectura), pedir con `curl -sI` rutas autenticadas (`/app`, `/admin`, `/empresa`, APIs que devuelven datos propios) y revisar `cache-control`, `cf-cache-status` y `age`. Deben llevar `no-store` o `private`, y el estado no debe ser `HIT`.
3. Repetir el mismo pedido sin cookie: la respuesta no debe ser la de la sesión anterior. Probar con una URL con parámetro distinto para no depender de una entrada previa.
4. Comprobar `Vary: Cookie` donde corresponda y que los recursos de `/static/` sí se cachean (con sello de versión) sin arrastrar contenido dinámico.
5. Revisar que las rutas con datos personales en el path no se cachean por extensión de archivo ni por tipo de contenido.

## Resultado esperado

`paso` si toda respuesta que depende de una sesión trae una política que impide guardarla en caché compartida y el borde no la sirve a otra petición. Un `HIT` sobre una ruta autenticada, o una regla de caché global sin excepciones, abre hallazgo crítico.

## Notas

Solo lectura, con sesiones sintéticas. No prueba la caché del navegador (V14.3.2 se cubre en revisión de cabeceras de la app) ni cachés internas del hosting: verificar en la documentación vigente del proveedor.
