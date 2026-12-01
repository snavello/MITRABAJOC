---
id: CAD-04
eje: CAD
titulo: Las acciones del CI están fijadas por SHA, con permisos mínimos y sin disparadores peligrosos
tipo: estatico
herramienta: revisión de workflows + zizmor o equivalente
entorno: codigo
destructivo: no
owasp: A03:2025
asvs: V13.3.2
cwe: CWE-250
activo: V8, V15
---

## Objetivo

Que el CI, que tiene acceso a secretos y al repositorio, no se pueda usar contra
el proyecto. Se mira lo que ejecuta (acciones de terceros), con qué poder (permisos
del token del workflow) y quién lo puede disparar (eventos). Hay campañas reales
de cuentas tomadas que abren PR de sondeo para robar secretos del CI.

## Cómo se corre

1. Listar todos los `uses:` de los workflows. Cada acción de terceros tiene que
   estar fijada a un SHA completo de 40 caracteres, no a una etiqueta ni a una rama;
   el comentario con la versión humana es una cortesía, no un control.
2. Verificar que cada workflow declara `permissions:` explícitos y mínimos (por
   defecto solo lectura), y que el permiso de escritura está por job y no global.
3. Buscar disparadores `pull_request_target` y `workflow_run`. Si existen, comprobar
   que no hacen checkout ni ejecutan código del PR; si no hacen falta, sacarlos.
   Notar que `actions/checkout` desde su versión 7 bloquea ese checkout (verificar en el registro de cambios vigente de la acción).
4. Buscar interpolaciones `${{ github.event.* }}` (título, rama, cuerpo del PR,
   mensaje de commit) dentro de `run:`: son inyección de comandos por construcción.
5. Verificar que los secretos no se pasan a pasos que corren código de un PR de
   un fork, y que los jobs que los usan están acotados a `main` o a un entorno con
   aprobación.
6. Correr `zizmor .github/workflows` (u otro analizador de workflows) y revisar
   los resultados contra los puntos anteriores.

## Resultado esperado

`paso` si todo `uses:` de terceros va por SHA, hay permisos explícitos mínimos y
ningún evento ni interpolación permite que un PR externo ejecute código con secretos.
Cualquier punto en contra abre hallazgo; el de permisos de escritura con evento
externo es el más grave.

## Notas

No evalúa el contenido de las acciones fijadas ni los permisos de la organización
(CAD-05 y CAD-06). Un SHA fijado puede ser malicioso desde el principio. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS no trata la seguridad del CI de forma directa. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS no trata la seguridad del CI de forma directa. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS no trata la seguridad del CI de forma directa.
