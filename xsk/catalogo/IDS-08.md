---
id: IDS-08
eje: IDS
titulo: El PIN, los pases y las cuentas de cada subsistema deben resistir adivinación y reuso
tipo: dinamico
herramienta: httpx desde Code
entorno: local
destructivo: si
owasp: A07:2025
asvs: V6.3.4
cwe: CWE-287
activo: V6, V8, V14
---

## Objetivo

Que las puertas que no son un login de rol (la landing interna con PIN, el
acceso por enlace directo a un documento con PIN propio, los pases que dejan
esos PIN y los usuarios propios de los subsistemas) tengan, cada una, un
control de fuerza comparable al de los logins y no se puedan saltear con una
cookie de otra puerta.

## Cómo se corre

1. Inventariar todas las puertas con PIN, pase o clave propia y anotar, para
   cada una, qué cookie emite, cuánto dura, con qué se firma y qué atado
   lleva (PIN vigente, rol, entorno).
2. En local, contra cada PIN: intentos fallidos en serie hasta ver el freno;
   rotar `X-Forwarded-For` y `X-Real-IP` para ver si el freno por origen se
   saltea; medir si el freno por origen permite que un tercero deje afuera al
   usuario legítimo.
3. Pases: modificar un byte de la firma, vencerlo, usar el pase de una
   puerta en otra, usar uno emitido en otro entorno que comparta el secreto de firma, reusar uno tras cambiar el PIN.
4. Verificar que una cookie de rol (sindicato, plataforma, afiliado,
   empresa) no vale como pase de otra puerta y al revés.
5. Cuentas propias de subsistemas: mismas pruebas de fuerza bruta y de clave
   transitoria que IDS-01 e IDS-09.

## Resultado esperado

`paso` si todas las puertas frenan la adivinación del PIN o de la clave sin
poder rotarse por cabecera, si un pase falsificado, vencido, de otra puerta o
de otro entorno se rechaza y si cambiar el PIN corta los pases. Una puerta
sin freno, o un pase que valga fuera de la suya, abre un hallazgo.

## Notas

Complementa IDS-01 (logins de rol) y AUT-05 (aislamiento de datos). El
secreto de firma y su rotación se verifican en DAT-01 y CAD-07. Escribe
registros de intentos: solo en local.
