---
id: AUT-06
eje: AUT
titulo: Las herramientas internas no deben existir fuera del entorno de Pruebas
tipo: dinamico
herramienta: httpx desde Code + lista de rutas del mapa funcional
entorno: demo
destructivo: no
owasp: A02:2025
asvs: V15.2.3
cwe: CWE-489
activo: V11, V12, V13
---

## Objetivo

Que lo que se construyó para el equipo (landing interna, laboratorio de
modelos, verificación de identidad, convenio y escalas, planes de Render,
mesa de implementación, fiesta, observabilidad, mapa funcional, herramientas
de trámites) no sea alcanzable en Demo ni en Producción: ni la pantalla, ni
la API, ni los archivos estáticos, ni la documentación.

## Cómo se corre

1. Sacar del mapa funcional el listado de rutas que dependen de la puerta de
   herramientas, del pase de la landing o de la marca de entorno.
2. Contra Demo (y Producción cuando exista), solo con GET y sin
   credenciales, pedir cada ruta, sus variantes con id y las de `/api/`.
   Repetir con HEAD y OPTIONS. Esperado: 404 uniforme, igual que una ruta que
   no existe.
3. Repetir con una sesión válida de cada rol y con un pase de Pruebas: la
   puerta tiene que cerrarse por entorno, no por permiso.
4. Buscar en el HTML, los `/static/`, la documentación de la API (`/docs`,
   `/openapi.json`) y el mapa del sitio referencias a esas rutas.
5. Confirmar que los hilos de fondo, avisos y variables de claves de esas
   herramientas no corren cuando la marca de entorno es de Demo o Producción.
6. Revisar cómo se decide el entorno: que una variable ausente o mal escrita
   deje la app en modo cerrado y no en modo Pruebas.

## Resultado esperado

`paso` si toda ruta interna responde 404 en los entornos sin distintivo, no
hay rastro en lo público y ausencia de variable no abre nada. Una ruta que
responde distinto de una inexistente, o una variable ausente que habilita las
herramientas, abre un hallazgo.

## Notas

Solo lectura contra Demo: la sesión de cada rol es de una cuenta sintética y el ingreso es el único pedido que no es de lectura. Que una herramienta existe en Pruebas no es
hallazgo: su protección ahí la cubren IDS-08 y AUT-05.
