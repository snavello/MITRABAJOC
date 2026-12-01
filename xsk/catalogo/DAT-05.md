---
id: DAT-05
eje: DAT
titulo: Los datos reales de implementación en Pruebas deben tratarse como producción
tipo: configuracion
herramienta: lectura de la API de Render + revisión de scripts de clonado (Code)
entorno: pruebas
destructivo: no
owasp: A02:2025
asvs: V14.2.4
cwe: CWE-200
activo: V11, V3
---

## Objetivo

Que el entorno de Pruebas, cuando guarda archivos y conversaciones reales de
un sindicato (mesa de implementación, tareas de implementación asistida), no
tenga una protección menor que la de producción para ese dato: quién entra,
adónde viaja, quién lo copia y cuándo se borra.

## Cómo se corre

1. Listar las tablas que guardan datos reales de implementación y confirmar
   que todo script que clona, recarga o borra datos (clonado de la demo,
   borrado de un sindicato, regularización de identificadores) las excluye por
   una lista que falle cerrada: un test que avise si aparece una tabla nueva
   sin decidir.
2. Con la API de Render en solo lectura, anotar quién tiene acceso al
   servicio y a la base de Pruebas, qué reglas de red entrantes tiene la base
   y si el acceso externo está cerrado.
3. Verificar que los backups y copias de Pruebas existen, están cifrados y
   tienen el mismo cuidado que los de producción (INF-03), y que el resguardo
   exportable solo lo baja el equipo.
4. Revisar que los archivos con datos personales solo los descargan quien
   corresponde, que cada descarga queda registrada y que ningún archivo viaja
   a un tercero (IA, mail, avisos) ni a un log o a Sentry.
5. Confirmar que existe una regla escrita de cuándo y cómo se migra el dato a
   producción o se borra, con su responsable.

## Resultado esperado

`paso` si nada de lo real se puede clonar o borrar por accidente, el acceso es
nominal y mínimo, y existe regla de retiro. Falta de exclusión o de acceso
cerrado abre un hallazgo; la falta de regla de retiro es del eje LEY (LEY-06).

## Notas

Solo lectura. No prueba la herramienta en sí (AUT-05).
