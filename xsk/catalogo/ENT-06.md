---
id: ENT-06
eje: ENT
titulo: Los decodificadores de archivos aceptan solo formatos permitidos y resisten las bombas
tipo: dinamico
herramienta: archivos de prueba armados a mano + medición de tiempo y memoria
entorno: local
destructivo: si
owasp: A06:2025
asvs: V5.2.6
cwe: CWE-409
activo: V1, V4, V8
---

## Objetivo

Que cada puerta que recibe un archivo (imágenes, PDF, planillas, documentos
adjuntos) acepte solo lo que declara, lo mida antes de decodificarlo y no se deje
consumir por un archivo chico que se expande enormemente. Un decodificador de
imágenes o de PDF es una superficie de ataque conocida y un solo pedido puede dejar
sin memoria a un servicio chico, afectando a todos los sindicatos.

## Cómo se corre

1. Inventariar todas las rutas que reciben archivos y, para cada una, qué
   decodificador usa, el tope de tamaño en bytes, el tope de píxeles o páginas y
   la lista de formatos admitidos.
2. Armar archivos hostiles y mandarlos a cada puerta: uno con extensión de imagen
   y contenido de otro tipo; una imagen de dimensiones enormes y pocos bytes; un
   PNG o WebP con cabecera que miente sobre el tamaño; un GIF o WebP animado con
   muchos cuadros; un PDF con miles de páginas, con objetos anidados o con flujo
   comprimido de gran expansión; un SVG con entidades, scripts y referencias
   externas; un archivo de cero bytes y uno truncado; un nombre con rutas (`../`).
3. Para cada caso, medir con `time` y la memoria máxima del proceso (`/usr/bin/time -v`
   o el monitor del contenedor) y comprobar que el servidor responde un error
   limpio, rápido, sin picos que afecten otros pedidos en paralelo.
4. Verificar que el control de tamaño y de píxeles ocurre mirando la cabecera, antes
   de decodificar, y que el formato se decide por el contenido y no por la extensión.
5. Con dos o tres pedidos simultáneos del caso más pesado, verificar que el cupo de
   lecturas simultáneas existe y que un pedido que no consigue turno recibe un
   error controlado.
6. Confirmar que el archivo rechazado no queda guardado ni en disco ni en la base.

## Resultado esperado

`paso` si cada archivo hostil se rechaza o se procesa dentro de los topes con error
controlado, sin agotar memoria ni tiempo. Un pico fuera de tope, un formato aceptado
por extensión o un archivo rechazado que igual se guardó abre hallazgo.

## Notas

No prueba vulnerabilidades específicas de una versión de la librería (eso es CAD-02
y CAD-10). El texto del documento como instrucción para el modelo es IA-02.
