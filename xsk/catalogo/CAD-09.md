---
id: CAD-09
eje: CAD
titulo: El JavaScript vendoreado tiene origen, huella y revisión de avisos
tipo: estatico
herramienta: sha256sum + OSV + revisión de documentación de origen
entorno: codigo
destructivo: no
owasp: A03:2025
asvs: V15.1.2
cwe: CWE-1104
activo: V15, V1, V6
---

## Objetivo

Las librerías de JavaScript copiadas dentro del repositorio no pasan por el
gestor de paquetes y por eso quedan fuera de la auditoría de CAD-02. Se verifica
que cada una tenga origen, versión y huella registradas, que el archivo sea el
oficial, y que alguien mire los avisos de esa versión.

## Cómo se corre

1. Listar todas las librerías de terceros en la carpeta de vendoreados y en
   cualquier otro lugar donde haya JavaScript, CSS o fuentes de terceros
   (buscar por `.min.js`, cabeceras de licencia y `import` de rutas externas).
2. Para cada una, verificar que hay un registro con: nombre, versión exacta, URL
   oficial de origen, licencia y SHA-256 de cada archivo.
3. Recalcular `sha256sum` de cada archivo y compararlo con el registro; confirmar
   que existe un test automático que lo hace en cada corrida.
4. Descargar el artefacto oficial de esa versión desde el origen declarado (paquete
   publicado o la entrega del proyecto) y comparar byte a byte con la copia.
5. Consultar los avisos de cada versión en OSV (`POST https://api.osv.dev/v1/query`
   con ecosistema `npm` y la versión) y en el repositorio del proyecto.
6. Confirmar que ninguna página carga scripts, estilos o fuentes desde un dominio
   ajeno, y que la política de contenido lo impide aunque alguien lo intente.

## Resultado esperado

`paso` si cada librería coincide con su origen oficial, la huella está registrada
y verificada por un test, y no hay avisos sin respuesta. Un archivo modificado, sin
registro o con aviso sin plazo abre hallazgo.

## Notas

Un registro de origen no prueba que la librería oficial sea inocua. La frecuencia
con la que se vuelve a mirar los avisos tiene que quedar escrita; si depende de la
memoria de alguien, es una observación.
