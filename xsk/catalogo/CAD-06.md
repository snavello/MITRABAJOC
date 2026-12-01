---
id: CAD-06
eje: CAD
titulo: Cuentas y tokens con acceso al repositorio y al hosting tienen segundo factor, alcance mínimo y vencimiento
tipo: configuracion
herramienta: gh api (solo lectura) + consola del hosting
entorno: pruebas
destructivo: no
owasp: A07:2025
asvs: V13.3.2
cwe: CWE-308
activo: V8, V15
---

## Objetivo

Que robar una contraseña o un token no alcance para tocar el código ni la
infraestructura. Se verifica quién tiene acceso, con qué segundo factor, qué puede
hacer cada credencial y cuándo vence. Es la puerta de entrada de una cuenta tomada.

## Cómo se corre

1. Inventariar las identidades con acceso: miembros y colaboradores del repositorio
   (`gh api repos/{repo}/collaborators`), claves de despliegue (`.../keys`),
   aplicaciones instaladas (`.../installations` o la página de la organización),
   miembros del espacio de trabajo en el hosting.
2. Para cada persona, comprobar que la cuenta tiene segundo factor activo; preferir
   llaves de seguridad o aplicaciones TOTP y no SMS. Si la organización exige el
   segundo factor, verificarlo en su configuración.
3. Listar los tokens personales y de aplicación del repositorio y del hosting. En
   GitHub, preferir los de grano fino con vencimiento; en el hosting, las claves de
   API de alcance fino atadas a un espacio de trabajo y con permisos por recurso
   (disponibles desde noviembre de 2026) en lugar de las anteriores de acceso total.
4. Para cada token: dueño, para qué se usa, permisos, fecha de creación y de
   vencimiento, y fecha de último uso si la consola lo informa. Un token sin
   vencimiento, sin dueño o con permisos de más es observación.
5. Verificar que las claves de despliegue y los tokens de CI son de solo lectura
   salvo que escriban a propósito.
6. Verificar que existe un camino documentado para bajar el acceso de una persona
   que se va (el mismo día).

## Resultado esperado

`paso` si todas las cuentas con acceso tienen segundo factor y cada token tiene
dueño, alcance acotado y vencimiento. Un acceso sin segundo factor o un token de
alcance total y sin vencimiento abre hallazgo.

## Notas

Las consultas necesitan un token de lectura y no devuelven el valor de ningún
secreto. No prueba robo de sesión ni ingeniería social. La rotación es CAD-07. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS trata las cuentas de la aplicación, no las del repositorio ni las del hosting. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS trata las cuentas de la aplicación, no las del repositorio ni las del hosting. El requisito de ASVS elegido (V13.3.2, mínimo privilegio sobre los secretos) es el más cercano: ASVS trata las cuentas de la aplicación, no las del repositorio ni las del hosting.
