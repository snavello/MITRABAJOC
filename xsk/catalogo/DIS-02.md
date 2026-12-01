---
id: DIS-02
eje: DIS
titulo: El agotamiento del pool o de las consultas debe degradar con 503, no colgar
tipo: dinamico
herramienta: k6 (carga/k6) + revisión
entorno: descartable
destructivo: si
owasp: A06:2025
owasp_2021: A04:2021
asvs: V13.1.2
asvs_4: V12.1.1
cwe: CWE-400
activo: V4
---

## Objetivo

Confirmar que los techos del engine y el cupo del panel (ya implementados,
`CLAUDE.md` punto 24) siguen convirtiendo la saturación en 503 con
`Retry-After`, no en cuelgue. Es el control que ya se corrigió; acá se
verifica que no haya regresado.

## Cómo se corre

1. Correr `carga/k6/test3_panel.js` contra el servicio descartable (ya dio APROBADO el
   2026-09-19 en una corrida anterior).
2. Confirmar 0 respuestas 500 y que los 503 traen `Retry-After`.
3. Revisar que `/detalle/*` y el asistente (fuera del cupo) no sean una vía
   de agotar el pool.

## Resultado esperado

`paso` si se mantiene el APROBADO. Es línea de base: si algún cambio lo
rompe, hallazgo.

## Notas

`destructivo: si`: tormenta de carga. Solo en un servicio descartable (decisión K3: Pruebas no se carga), creado con el plan de Render que se quiere evaluar.
