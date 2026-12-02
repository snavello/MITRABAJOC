---
id: CAD-10
eje: CAD
titulo: El runtime y los binarios del sistema están en una versión con parches
tipo: configuracion
herramienta: API del hosting (solo lectura) + boletines oficiales
entorno: pruebas
destructivo: no
owasp: A03:2025
asvs: V15.2.1
cwe: CWE-1104
activo: V4, V8, V15
---

## Objetivo

Los avisos de las librerías no cubren lo que corre por debajo: el intérprete, la
base de datos, y los programas del sistema que procesan archivos (PDF, imágenes,
OCR). Se verifica qué versión corre de cada uno y que sea una con parches de
seguridad vigentes, incluyendo los cambios que piden acción propia, como
reconstruir extensiones compiladas.

## Cómo se corre

1. Inventariar el runtime: versión exacta del intérprete en cada entorno (archivo de
   versión del repositorio, variables del servicio, `python --version` por la consola
   del servicio) y la del servidor de base de datos (`SELECT version();`).
2. Inventariar los binarios y bibliotecas del sistema que usa la app: lectores de
   PDF, decodificadores de imágenes, OCR, y cualquier paquete que instale el script
   de construcción. Obtener su versión con el gestor del sistema.
3. Contrastar cada versión con la última de su rama de mantenimiento en la fuente
   oficial (python.org y su guía de versiones, postgresql.org y su página de
   seguridad) y con OSV o el rastreador de la distribución para los del sistema.
4. Verificar que la rama del intérprete y la de la base siguen con soporte de
   seguridad y anotar la fecha de fin de soporte.
5. Leer las notas de la versión de parche de la base de datos y comprobar si exige
   acciones adicionales (por ejemplo, reconstruir extensiones en C) y que se hicieron.
6. Verificar que existe un procedimiento y un responsable para subir de parche
   en un plazo definido, y que Pruebas y Demo no quedaron en versiones distintas.

## Resultado esperado

`paso` si cada componente está en la última versión de parche de su rama, la rama
tiene soporte y las acciones adicionales se hicieron. Un parche pendiente con
aviso de severidad alta, o una rama fuera de soporte, abre hallazgo.

## Notas

No ve lo que el proveedor del hosting gestiona por debajo de la imagen. Las
vulnerabilidades de los decodificadores se prueban con archivos hostiles en ENT-06.
