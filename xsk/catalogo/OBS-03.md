---
id: OBS-03
eje: OBS
titulo: Las acciones sensibles de los cuatro paneles dejan bitácora que no se puede editar
tipo: revision
herramienta: revisión de código + prueba local de cada acción
entorno: local
destructivo: si
owasp: A09:2025
asvs: V16.2.1
cwe: CWE-778
activo: V3, V1, V5
---

## Objetivo

Que toda acción sensible de plataforma, sindicato, afiliado y empresa quede
registrada con quién, qué, sobre qué, cuándo y desde dónde, y que ese registro
no pueda editarse ni borrarse desde la propia app.

## Cómo se corre

1. Armar la lista de acciones sensibles por panel: alta, baja y cambio de
   usuarios y permisos, restablecimiento de claves, cambios de configuración,
   descargas de listados con datos personales, borrados, cambios de mail o de
   identidad y toda acción sobre dinero o credenciales de terceros.
2. Para cada una, buscar en el código el registro que deja y qué campos
   guarda; marcar las que no dejan nada o dejan algo incompleto.
3. En local, ejecutar cada acción y leer el registro resultante: que incluya
   al actor real (no el de la sesión de otro), el objeto afectado y el
   valor antes y después cuando corresponde, sin secretos ni claves.
4. Intentar editar o borrar el registro por las rutas de la app: tiene que
   ser imposible, y el rol de base de la app no debe poder modificarlo si el
   diseño lo permite.
5. Confirmar que el registro sale a un lugar que el atacante con la app
   comprometida no alcance y que tiene retención definida.

## Resultado esperado

`paso` si toda acción de la lista deja registro completo e inmutable desde la
app. Una acción sin registro, o registro editable, abre un hallazgo.

## Notas

Complementa DAT-03 (datos personales en logs) y LEY-06. Verifica el registro, no quién lo revisa: eso es
OBS-02 y OBS-04.
