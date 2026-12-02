---
id: IDS-00
eje: IDS
titulo: Título corto, en infinitivo o como pregunta
tipo: dinamico
herramienta: httpx desde Code
# entorno: codigo | local | descartable | pruebas | demo (pruebas y demo, solo lectura)
entorno: pruebas
destructivo: no
owasp: A07:2025
asvs: V6.3.1
cwe: CWE-307
# Opcionales: owasp_llm: LLM01:2026 (eje IA) y owasp_agentes: ASI02 (si trata de agentes).
# Un test nuevo no lleva owasp_2021 ni asvs_4: son solo de lo migrado.
activo: el activo del modelo de amenazas que este test protege
# Opcional: salida: si  (para salir a producción, su último resultado tiene que ser paso)
---

## Objetivo

Qué amenaza cubre y por qué importa en un sistema como este.

## Cómo se corre

Pasos concretos y repetibles. Si es un script, cuál y con qué argumentos.
Si es una revisión, qué archivos y qué se busca.

## Resultado esperado

Qué tiene que pasar para marcar `paso`. Qué observación abre un hallazgo.

## Notas

Lo que no entra arriba: limitaciones, qué NO prueba este test.
