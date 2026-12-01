---
id: ENT-09
eje: ENT
titulo: Los datos que carga un sindicato u operador no ejecutan script cuando otro los ve
tipo: dinamico
herramienta: httpx desde Code + navegador automatizado
entorno: local
destructivo: si
owasp: A05:2025
asvs: V1.2.1
cwe: CWE-79
activo: V3, V6, V1
---

## Objetivo

Que lo que escribe quien administra un sindicato, o cualquier operador (noticias,
beneficios, avisos, formularios, nombres de campos, descripciones, datos de
seccionales y de empresas, mensajes del chat de trámites), no pueda ejecutar código
en el navegador de un afiliado o de otro operador. Es XSS almacenado: el que
escribe tiene permiso legítimo, pero la víctima tiene otros privilegios, y una cuenta
tomada convierte esto en un camino de elevación.

## Cómo se corre

1. Inventariar todos los campos de texto que una persona guarda y otra ve: por
   cada uno, quién escribe, quién lee y por qué pantalla o respuesta de la API
   sale (HTML renderizado en servidor, JSON dibujado por JavaScript, correo, aviso
   push, exportación).
2. En la app local, cargar en cada campo una batería de cargas de cada clase: etiquetas de
   script, atributos de evento en imágenes y SVG, cierre de atributo con manejador,
   enlaces con esquema ejecutable, cierre de script dentro de datos incrustados en una
   página, expresiones de plantilla, comillas y barras invertidas, y caracteres Unicode de
   control.
3. Navegar como cada rol que lo ve, con un navegador automatizado y la consola
   abierta, y registrar si algún manejador se ejecuta o si la estructura de la página
   cambia. Verificar el código fuente de cada respuesta.
4. Revisar en las plantillas todos los usos de la marca de confianza (`|safe`,
   `Markup`) y en el JavaScript todo uso de `innerHTML`, `insertAdjacentHTML` y
   `document.write`: cada uno tiene que justificarse y recibir solo datos saneados.
5. Comprobar el contexto: texto, atributo, URL, JavaScript y estilo se escapan cada
   uno de forma distinta; mirar los enlaces cuyo destino lo carga un usuario.
6. Verificar que las imágenes subidas se sirven con tipo de contenido correcto y
   que una imagen vectorial con script no se ejecuta al abrirla directamente.
7. Confirmar que la política de contenido bloquea la ejecución aunque el escape falle.

## Resultado esperado

`paso` si todo dato hostil se muestra como texto inerte en todos los contextos y
nada se ejecuta. Un solo manejador ejecutado, un enlace `javascript:` activo o un
`innerHTML` con dato no saneado abre hallazgo.

## Notas

Escribe en la base local. No prueba XSS reflejado ni del lado del cliente sin
persistencia. El resultado de la IA dibujado en pantalla es IA-05.
