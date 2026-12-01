# Catálogo de tests de XSK

Un archivo por test, nombrado por su id (`IDS-01.md`). Genérico: describe
**qué** se verifica y **cómo**, para cualquier sistema; lo que cambia por
proyecto (URLs, cuentas, entorno) sale de `proyectos/<nombre>/configuracion.md`.

Formato en `_plantilla.md`. El motor (`motor/registro.py`) valida cada
archivo y falla nombrando la clave que falta.

## Los once ejes

| Sigla | Eje |
|---|---|
| IDS | Identidad y sesiones |
| AUT | Autorización y aislamiento |
| ENT | Entradas |
| IA | Superficie de la IA |
| DAT | Datos y criptografía |
| DIS | Disponibilidad y abuso |
| INF | Infraestructura |
| PER | Perímetro |
| CAD | Cadena de suministro y desarrollo con agentes |
| OBS | Detección y respuesta |
| LEY | Protección de datos |

PER y CAD salieron de INF en la revisión de diciembre de 2026 (decisión K4 de
XSSK). INF-01, INF-04 e INF-05 se conservan con su id y apuntan a los tests
que los detallan: INF-01 e INF-04 a los del eje CAD, INF-05 a los del eje PER.

## Tipos de test

| tipo | Qué es | Quién lo corre |
|---|---|---|
| `revision` | lectura del código con criterio de seguridad | Code con `security-review` / `code-review` + la skill `xsk` |
| `estatico` | herramienta sobre el código o las dependencias sin ejecutar nada | Code (`bandit`, `semgrep`, `pip-audit`, `gitleaks`…) |
| `dinamico` | pedidos reales contra el entorno de prueba | Code (`httpx`, Playwright, `k6`) |
| `configuracion` | consulta a la API del hosting / DNS / perímetro | Code (API de Render, Cloudflare, GitHub) |
| `manual` | lo que solo una persona puede verificar | la persona, con Code guiando |

## Reglas

- **`destructivo: si`** marca un test que altera datos o tira el servicio
  (carga, fuerza bruta que bloquea cuentas, borrado). Solo corre en los
  entornos que `configuracion.md` del proyecto autoriza, nunca por defecto.
- Cada test nombra el **activo** que protege. Si no protege ninguno del
  modelo de amenazas del proyecto, no entra al alcance.
- Referencias: `owasp` es el Top 10:**2025** (`A07:2025`), `asvs` un
  requisito de ASVS **5.0** que exista en `xsk/motor/asvs_5.txt` (`V6.3.1`) y
  `cwe` (`CWE-307`). Los tests del eje IA pueden sumar `owasp_llm`
  (`LLM01:2026`) y los que tratan de agentes `owasp_agentes` (`ASI02`). Lo
  que ya existía antes de la migración conserva lo anterior en `owasp_2021` y
  `asvs_4`; un test nuevo no lleva esas dos claves. Si un test no cae en
  ninguna categoría de OWASP, `owasp: -` y se explica en el cuerpo por qué.
  Los estándares y su validación viven en `xsk/motor/estandares.py`.
- **`entorno`** dice dónde corre: `codigo` (revisión y análisis estático),
  `local` (lo que rompe datos o prueba lógica con escrituras), `descartable`
  (carga y lo que necesita la infraestructura real, en un servicio creado para
  la corrida) o `pruebas` / `demo` (solo lectura). Un test `destructivo: si`
  nunca va con `pruebas` ni `demo`.
- El catálogo **crece con cada proyecto** y nunca se recorta: un test que
  para este sistema no aplica se marca `no_aplica` en la corrida, no se
  borra del catálogo.
