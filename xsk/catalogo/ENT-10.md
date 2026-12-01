---
id: ENT-10
eje: ENT
titulo: Las condiciones excepcionales fallan cerrado
tipo: dinamico
herramienta: httpx desde Code + fallas inyectadas en local
entorno: local
destructivo: si
owasp: A10:2025
asvs: V16.5.3
cwe: CWE-636
activo: V2, V5, V6
---

## Objetivo

Que cuando algo sale mal (una excepción, un dato imposible, una base que no
responde, un tercero caído, un campo ausente) el sistema deniegue y avise, y no
permita. El riesgo es la rama de error que concede acceso, saltea una validación,
deja una operación a medias, devuelve datos de otro sindicato o revela detalles
internos. Se prueba adrede lo que el camino normal nunca ejercita.

## Cómo se corre

1. Inventariar los puntos donde una excepción se captura: `except` amplios, `try`
   que devuelven un valor por defecto, y funciones de permisos, firma, límites y
   validación. Para cada una, preguntar qué resultado tiene el fallo: ¿se concede,
   se deniega o se ignora?
2. Pedir a cada ruta autenticada y a cada API: sin sesión, con sesión vencida, con
   cookie corrupta o de otro rol, con cuerpo vacío, truncado, con tipos
   equivocados (texto donde va un número, lista donde va un objeto), con valores
   enormes, con ids inexistentes y con campos extra. Verificar que la respuesta es
   un error genérico con código y que nunca expone trazas, consultas ni rutas.
3. Con la app local, provocar fallas: apagar la base en medio de un pedido, agotar el
   pool de conexiones, cortar la red hacia cada tercero (IA, mail, pagos, geocodificador),
   y devolver respuestas mal formadas desde un servidor falso. Comprobar que el
   sistema degrada (error claro) y que un permiso, una firma o un freno nunca se
   saltea por la falla.
4. Verificar que las operaciones de varios pasos son atómicas: forzar el error en el
   segundo paso y comprobar que no queda el primero a medias.
5. Verificar que existe un manejador final para todo lo no previsto y que deja
   referencia en el registro sin exponer detalle.
6. Revisar las lecturas de configuración: ante una variable ausente o inválida, el
   arranque tiene que fallar, no continuar con un valor inseguro.

## Resultado esperado

`paso` si toda falla produce denegación o error controlado, sin acceso, sin
datos ajenos, sin detalle técnico y sin estados parciales. Cualquier camino de error
que conceda, filtre o deje datos inconsistentes abre hallazgo.

## Notas

No simula ataques de agotamiento a escala (DIS-01 y DIS-02). No prueba fallas de
infraestructura del hosting. Las caídas de terceros como disponibilidad son DIS-05.
