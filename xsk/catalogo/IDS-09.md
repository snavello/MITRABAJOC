---
id: IDS-09
eje: IDS
titulo: La política de claves debe seguir la guía vigente y rechazar claves filtradas
tipo: dinamico
herramienta: httpx desde Code + lectura dirigida de auth
entorno: local
destructivo: si
owasp: A07:2025
asvs: V6.2.12
cwe: CWE-521
activo: V6
---

## Objetivo

Que las claves que elige una persona se validen como pide la guía vigente
(NIST SP 800-63B-4, julio de 2025): largo mínimo de 15 caracteres cuando la
clave es el único factor, sin reglas de composición, comparación contra una
lista de claves comprometidas y sin vencimiento periódico forzado. Cubre
todas las puertas donde se elige o cambia una clave: registro, cambio propio,
primer ingreso con clave transitoria, recuperación y los subsistemas con
usuarios propios.

## Cómo se corre

1. Listar cada puerta donde una persona fija una clave y qué reglas aplica
   el servidor (no el navegador): largo mínimo y máximo, composición, lista
   de comprometidas, contexto (nombre, CUIL, sindicato, la clave transitoria).
2. En local, enviar directo al servidor: claves cortas, de 14 y de 15
   caracteres, de 64 o más, solo espacios, con Unicode, las más usadas de una
   lista pública de claves filtradas, el propio CUIL, la clave transitoria
   repetida.
3. Confirmar que una clave larga sin símbolos ni mayúsculas se acepta y que
   no hay vencimiento periódico; que se verifica exactamente lo que se tipeó
   (sin truncar ni cambiar mayúsculas).
4. Revisar cómo se guarda: algoritmo, costo y migración (OWASP prefiere
   Argon2id y da 600.000 vueltas como valor recomendado de PBKDF2-HMAC-SHA256);
   ver IDS-05 para el detalle del hash.
5. Mirar las claves transitorias: aleatoriedad, vencimiento y que obliguen a
   elegir una definitiva.

## Resultado esperado

`paso` si todas las puertas aplican las mismas reglas en el servidor y
rechazan una clave de la lista de comprometidas o de contexto. Una puerta con
reglas más flojas que las demás, o sin lista de comprometidas, abre un
hallazgo; la decisión de cuánto subir el mínimo es de SDN y se registra.

## Notas

No mide la fortaleza de claves ya existentes. Escribe cuentas: solo en local.
