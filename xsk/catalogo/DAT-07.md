---
id: DAT-07
eje: DAT
titulo: La verificación de identidad no debe guardar imágenes ni datos biométricos
tipo: dinamico
herramienta: httpx desde Code + consultas SQL + proxy de captura local
entorno: local
destructivo: si
owasp: A06:2025
asvs: V14.2.6
cwe: CWE-312
activo: V12
---

## Objetivo

Que la herramienta que manda selfie y documento a un tercero no deje copia
propia de ninguna imagen ni de ningún dato biométrico, y que el caso que sí
se guarda (para medir) no pueda volver a una persona: sin CUIL, nombre,
documento ni imagen. Cubre la memoria, el disco, la base, los logs, los
errores y lo que se manda al tercero.

## Cómo se corre

1. En local, con el proveedor reemplazado por un emisor de prueba que
   registre lo que recibe, correr el recorrido completo con imágenes
   sintéticas marcadas (una cadena reconocible en el EXIF y en el nombre del
   archivo).
2. Al terminar, buscar esas marcas en: todas las tablas de la base (volcado),
   el disco de la app, los logs, los avisos a Telegram y Sentry, las
   respuestas y los encabezados.
3. Provocar fallas: tercero caído, saldo agotado, imagen inválida, corte a
   mitad. La imagen no puede quedar en un archivo temporal ni en el cuerpo de
   un error.
4. Verificar con el emisor de prueba qué se le manda: solo lo necesario, sin
   el CUIL de la persona ni más metadatos que los exigidos, y con la opción de
   que el proveedor no conserve la sesión (a confirmar cuál es el valor por
   defecto de la cuenta).
5. Probar el tope de intentos por persona y que la respuesta de error no sirva
   para enumerar documentos.

## Resultado esperado

`paso` si las marcas no aparecen en ningún lugar propio, el caso guardado no
contiene identidad y las fallas no dejan restos. Una imagen o un puntaje
vinculable a una persona guardados abre un hallazgo Alto (dato biométrico, ver
LEY-07).

## Notas

No ve lo que el proveedor guarda de su lado (LEY-03 y LEY-07). Escribe datos:
solo en local.
