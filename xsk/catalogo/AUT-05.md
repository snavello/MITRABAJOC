---
id: AUT-05
eje: AUT
titulo: Los subsistemas con usuarios propios no deben cruzar datos ni sesiones entre proyectos
tipo: dinamico
herramienta: httpx desde Code
entorno: local
destructivo: si
owasp: A01:2025
asvs: V8.4.1
cwe: CWE-639
activo: V10, V11, V6
---

## Objetivo

Que la mesa de implementación (usuarios del sindicato y del equipo) y la venta
de entradas (afiliados con legajo, operadores de admin y de puerta) mantengan
el aislamiento que declaran: un proyecto o un evento no puede leer ni escribir
sobre otro, un rol bajo no puede hacer lo del alto y la cookie de un
subsistema no abre otro.

## Cómo se corre

1. Armar en local dos proyectos de la mesa con un usuario cada uno, y dos
   eventos de la venta con sus operadores y afiliados.
2. Con el usuario del proyecto A, pedir por id y por código recursos del B:
   tarjetas, archivos, relaciones, descargas, exportación, avisos. Probar GET
   y también escritura (responder, cerrar, editar, subir, borrar). La
   respuesta debe ser la misma para un recurso ajeno que para uno inexistente.
3. Con el rol sindicato de la mesa, pedir lo reservado al equipo (notas
   internas, eventos internos, exportación) y las acciones de otro lado de una
   aprobación.
4. En la venta, con un operador de puerta llamar a las rutas de admin
   (padrón, cortesías, configuración, operadores); con un afiliado, a las de
   operador; con el operador del evento A, al evento B.
5. Cruzar cookies: usar la de un subsistema en las rutas de otro y en las de
   los cuatro roles de la app, y al revés.
6. Revisar que toda ruta de estos subsistemas esté clasificada por rol y que
   una sin clasificar se rechace.

## Resultado esperado

`paso` si cada intento ajeno devuelve 404 o 403 uniforme sin dato alguno, sin
efecto de escritura, y ninguna cookie cruza de subsistema. Cualquier lectura o
escritura ajena abre un hallazgo Alto o Crítico según el dato.

## Notas

No prueba el cobro (ENT-07) ni el PIN de entrada (IDS-08). Escribe datos: solo
en local con proyectos sintéticos.
