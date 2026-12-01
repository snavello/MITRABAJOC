---
id: PER-09
eje: PER
titulo: Cuenta del perímetro: segundo factor, tokens mínimos, auditoría y bloqueo del registrador; y qué pasa si el perímetro cae
tipo: manual
herramienta: revisión de la consola de Cloudflare y del registrador, con la persona dueña
entorno: demo
destructivo: no
owasp: A07:2025
asvs: V6.3.3
cwe: CWE-308
activo: V14, V13
---

## Objetivo

Que quien controla el perímetro y el dominio no pueda ser tomado con una sola credencial. Quien entra a la cuenta de Cloudflare o del registrador puede apagar el WAF, cambiar el DNS o desviar todo el tráfico: es el activo de mayor palanca de la plataforma. Y que, si el perímetro cae o se apaga, haya un camino conocido y ensayado para seguir sirviendo.

## Cómo se corre

1. Con la persona dueña, en la consola de Cloudflare: usuarios y miembros de la cuenta, rol de cada uno y segundo factor activo (preferentemente llave de seguridad o aplicación; el SMS es lo más débil). Ningún miembro sin segundo factor.
2. Tokens de API: listar los tokens vigentes, su alcance (zona y permisos), IP permitidas, vencimiento y último uso. Cada token debe tener el mínimo necesario y dueño; ningún token con «todos los permisos» o sin vencimiento si no hay razón escrita.
3. Registro de auditoría de la cuenta: confirmar que está disponible, quién lo mira y que un cambio de DNS o de reglas deja huella.
4. Registrador del dominio: segundo factor, bloqueo de transferencia (registrar lock) y, si el registrador lo ofrece, bloqueo del registro, contacto de recuperación con un correo del propio dominio que no dependa de la misma cuenta de Cloudflare.
5. Renovación del dominio: fecha, renovación automática y quién recibe el aviso.
6. Plan de caída del perímetro, de papel: qué se hace si Cloudflare tiene un incidente o la cuenta se bloquea (quién puede apuntar el DNS directo al hosting, cuánto tarda la propagación, qué reglas se pierden mientras tanto, cómo se vuelve). Hay constancia de que se ensayó.

## Resultado esperado

`paso` si todos los miembros y el registrador tienen segundo factor, los tokens son mínimos y vencen, la auditoría se mira y existe un plan de caída ensayado. Un acceso sin segundo factor, un token amplio sin dueño o la ausencia de plan abren hallazgo. Lo que no se pueda mostrar en pantalla queda `no_aplica` con la nota de qué lo reemplaza.

## Notas

Es un test manual: lo único que se puede hacer desde afuera es comprobar por API de lectura la lista de miembros y de tokens si el rol del token lo permite. Ensayar la caída del perímetro (apuntar el DNS directo) es una operación con riesgo y pertenece a un test destructivo en el entorno descartable. Se relaciona con CAD-06 (cuentas y tokens del repositorio y del hosting). El requisito de ASVS elegido (V6.3.3, segundo factor para entrar) es el más cercano: ASVS trata las cuentas de la aplicación, no las del perímetro ni las del registrador. El requisito de ASVS elegido (V6.3.3, segundo factor para entrar) es el más cercano: ASVS trata las cuentas de la aplicación, no las del perímetro ni las del registrador. El requisito de ASVS elegido (V6.3.3, segundo factor para entrar) es el más cercano: ASVS trata las cuentas de la aplicación, no las del perímetro ni las del registrador.
