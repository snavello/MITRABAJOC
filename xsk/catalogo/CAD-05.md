---
id: CAD-05
eje: CAD
titulo: La rama que despliega está protegida y los archivos que mandan piden revisión
tipo: configuracion
herramienta: gh api (solo lectura) + revisión de CODEOWNERS
entorno: pruebas
destructivo: no
owasp: A08:2025
asvs: V15.2.5
cwe: CWE-284
activo: V15, V8
---

## Objetivo

Que nadie, ni una cuenta tomada ni un agente con token, pueda llevar código a la
rama que dispara el despliegue sin que otra persona lo vea y sin que pasen los
controles. Y que los archivos que deciden qué se ejecuta y con qué poder (flujos de
CI, requisitos, configuración de agentes, despliegue, migraciones) exijan revisión
de un dueño nombrado.

## Cómo se corre

1. `gh api repos/{repo}/branches/{rama}/protection` (o los conjuntos de reglas:
   `gh api repos/{repo}/rulesets`) para cada rama que despliega a algún entorno.
2. Verificar: PR obligatorio, al menos una aprobación, que la aprobación se
   descarte cuando llegan commits nuevos, checks de estado obligatorios (los de
   CAD-02 y los tests), historial lineal o sin fuerza de empuje, y que la regla
   también rija para quienes administran (sin excepción de bypass amplia).
3. Confirmar que la rama no se puede borrar ni reescribir con `push --force`.
4. Leer el archivo de dueños de código y comprobar que cubre: flujos de CI,
   archivos de requisitos, configuración y skills de los agentes, definición del
   despliegue, migraciones, y el propio archivo de dueños. La revisión de dueños
   tiene que estar activada como requisito de la protección.
5. `gh api repos/{repo}/actions/permissions` y `.../workflow`: el token por defecto
   de los workflows en solo lectura y sin permiso para aprobar PR.
6. Confirmar con una consulta de solo lectura quiénes son los bypassers y claves de
   despliegue con escritura sobre la rama.

## Resultado esperado

`paso` si empujar directo a la rama que despliega es imposible para cualquier
cuenta, y un cambio en los archivos listados no se integra sin un dueño distinto
del autor. Una regla ausente, evitable por administración o sin dueños en esos
archivos abre hallazgo.

## Notas

Con una sola persona que revisa, la aprobación de otro es operativamente difícil:
si el equipo es de una sola persona, registrar la limitación como riesgo aceptado con
fecha de revisión, no como `paso`. No prueba empujando de verdad (sería destructivo). El requisito de ASVS elegido (V15.2.5, protecciones extra sobre lo que se considera peligroso) es el más cercano: ASVS no trata la protección de ramas ni la revisión de cambios. El requisito de ASVS elegido (V15.2.5, protecciones extra sobre lo que se considera peligroso) es el más cercano: ASVS no trata la protección de ramas ni la revisión de cambios. El requisito de ASVS elegido (V15.2.5, protecciones extra sobre lo que se considera peligroso) es el más cercano: ASVS no trata la protección de ramas ni la revisión de cambios.
