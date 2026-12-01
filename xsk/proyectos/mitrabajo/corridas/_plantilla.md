---
fecha: 2026-01-01 00:00
eje: IDS
entorno: pruebas
iteracion: 1
version_app: Admin 0.00.00 / Trabajador 0.00.00 / Plataforma 0.00.00
commit: hash del commit que corría en el entorno
---

Nombre del archivo: `AAAA-MM-DD-HHMM-EJE.md`.

El campo `eje` es texto libre (puede ser «varios»). La antigüedad de la última corrida de cada eje se calcula de las líneas de resultado: el eje de `IDS-01` es `IDS`.

## Resultados

Una línea por test, con esta forma exacta (el motor la lee):

- IDS-01: paso — nota corta o evidencia
- IDS-02: fallo — abre H-0001
- IDS-03: no_aplica — por qué no aplica en este sistema
- IDS-04: error — qué impidió correrlo (un error NO es un paso)

## Observaciones

Lo que se vio y no es un resultado de test: comportamiento raro, algo para
otro eje, un test que habría que sumar al catálogo.
