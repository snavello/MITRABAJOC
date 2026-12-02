---
id: IDS-07
eje: IDS
titulo: El ingreso con Google solo debe abrir cuentas ya registradas y solo con una identidad verificada
tipo: dinamico
herramienta: httpx desde Code + lectura dirigida de google_auth
entorno: local
destructivo: si
owasp: A07:2025
asvs: V6.8.1
cwe: CWE-287
activo: V6, V3
---

## Objetivo

Que Google funcione solo como identidad alternativa de una cuenta que ya
existe, nunca como puerta para crear una ni para entrar a la de otra
persona. Cubre la validación del token (firma, emisor, audiencia,
vencimiento, `nonce`), el estado del flujo (`state`), la verificación del
mail y la regla de que un mismo mail no pueda apuntar a dos cuentas.

## Cómo se corre

1. Revisar el módulo de ingreso con Google y sus rutas de retorno: qué
   claims se exigen, de dónde salen las claves públicas y qué pasa ante
   cualquier excepción (tiene que fallar cerrado).
2. En local, con Google reemplazado por un emisor de prueba, devolver al
   retorno del flujo tokens armados a propósito: firma inválida, algoritmo
   `none` o cambiado, `aud` de otro cliente, `iss` ajeno, vencido, `nonce`
   distinto, `email_verified` falso o ausente, `state` repetido o de otra
   sesión, código ya usado.
3. Armar los casos de cuenta: mail que no está en ninguna ficha, mail
   presente en dos cuentas del mismo rol, mail de una cuenta con clave
   transitoria pendiente, cuenta de afiliado sin identidad probada que
   comparte CUIL con un operador, `sub` ya atado a otra cuenta.
4. Repetir con cada rol que ofrece el botón (afiliado, empresa, panel) y
   con las rutas apagadas (sin credenciales de Google configuradas).

## Resultado esperado

`paso` si cada token defectuoso se rechaza sin abrir sesión y con un mensaje
que no revele si el mail existe, si ningún camino crea una cuenta nueva, si
un mail ambiguo no ingresa a ninguna y si con la función apagada las rutas
responden 404. Que una sola de las condiciones de arriba falle abre un
hallazgo; si deja entrar a una cuenta ajena, es Crítico.

## Notas

No prueba la seguridad de Google ni de su consola OAuth (URI de retorno
registradas, pantalla de consentimiento: eso se mira a mano en la consola).
Escribe cuentas de prueba: solo en local.
