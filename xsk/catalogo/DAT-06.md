---
id: DAT-06
eje: DAT
titulo: Las claves de terceros guardadas en la base deben protegerse y poder rotarse
tipo: revision
herramienta: security-review + lectura dirigida (Code)
entorno: local
destructivo: no
owasp: A04:2025
asvs: V13.3.1
cwe: CWE-312
activo: V13, V8
---

## Objetivo

Que las claves de proveedores que una persona puede pegar desde una pantalla
interna (modelos de lenguaje de otros proveedores, evaluación de modelos)
no queden legibles en la base, en las respuestas, en los logs ni en los
respaldos, y que se puedan rotar y revocar sin tocar el código.

## Cómo se corre

1. Identificar toda columna o tabla que guarde una clave de un tercero y
   revisar cómo se escribe: cifrado con una clave aparte del secreto de
   sesión, con rotación posible, o en claro.
2. Revisar las rutas de lectura: la pantalla debe mostrar solo que existe
   una clave (o sus últimos caracteres), nunca el valor, ni en HTML, ni en
   JSON, ni en el exportable.
3. Con una cuenta de plataforma sin permiso para editar, y con una de
   sindicato, intentar leer o escribir esas rutas.
4. Buscar el valor de una clave de prueba en los logs de la aplicación, en
   lo que envía a Sentry y a Telegram, en el volcado de la base y en las
   consultas lentas registradas.
5. Revisar qué pasa si una clave se pega por error: cómo se revoca en el
   proveedor, quién lo hace y si hay un inventario de claves con dueño
   (CAD-07).
6. Confirmar que una variable de entorno con el mismo nombre toma
   precedencia y que la pantalla no permite pisarla.

## Resultado esperado

`paso` si el valor nunca vuelve a salir de la base, el almacenamiento es
cifrado o la clave tiene alcance mínimo y vencimiento, y existe un camino
documentado de revocación. Una clave en claro en base, log o respuesta abre un
hallazgo Alto; con alcance amplio, Crítico.

## Notas

No prueba la seguridad del proveedor. Las claves del hosting o de pagos
se cubren en INF-06 y ENT-07.
