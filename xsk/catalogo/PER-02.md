---
id: PER-02
eje: PER
titulo: La IP del visitante que usa la app para sus frenos no se puede falsificar
tipo: revision
herramienta: revisión de código + curl contra cabeceras
entorno: pruebas
destructivo: no
owasp: A07:2025
asvs: V15.3.4
cwe: CWE-348
activo: V6, V4
---

## Objetivo

Que la dirección IP con la que la aplicación frena intentos de ingreso, registros y pedidos de IA salga de un dato que el visitante no puede escribir. Si el freno se calcula con una cabecera que el cliente controla, rotarla evita el freno por completo.

## Cómo se corre

1. Identificar en el código la función única que determina la IP del cliente y todos los lugares que la usan (frenos de los ingresos, del PIN, de la recuperación de clave, del registro, de las rutas que gastan IA, de la consulta del convenio).
2. Confirmar contra la documentación vigente de Cloudflare qué cabecera lleva la IP del visitante: la documentación confirma `CF-Connecting-IP`, y que si el pedido ya trae `X-Forwarded-For`, Cloudflare agrega al final la IP que ve, de modo que lo que mandó el cliente queda primero.
3. Verificar que el código toma la IP de la cabecera que escribe el perímetro (o el último valor agregado por un proxy de confianza), nunca el primero de una lista que el cliente puede encabezar. Ver qué pasa con `X-Forwarded-For` y `X-Real-IP` enviados por el cliente.
4. Verificar que la cabecera del perímetro solo se acepta cuando el pedido vino realmente del perímetro (PER-01): si el origen se alcanza directo, cualquiera la escribe.
5. Comprobación por red en Pruebas: dos `curl -sI -H 'X-Forwarded-For: 203.0.113.7' https://<dominio>/healthz` con valores distintos no deben cambiar nada observable; la comprobación del freno en sí es de IDS-01.
6. Revisar qué pasa cuando la cabecera falta (no debe caer en una IP fija compartida por todos ni en una vacía que habilite saltear el freno).

## Resultado esperado

`paso` si la IP de los frenos proviene de un dato no manipulable por el visitante, con una única implementación, y rotar `X-Forwarded-For` no produce IP distintas. Si se acepta un valor escrito por el cliente, o si hay más de una implementación con criterios distintos, se abre hallazgo.

## Notas

Es revisión: la prueba de fuerza bruta rotando la cabecera es de IDS-01 (destructivo, en el entorno local o el descartable). No prueba el comportamiento detrás de otros proxies que se agreguen en el futuro.
