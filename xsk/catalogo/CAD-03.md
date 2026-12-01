---
id: CAD-03
eje: CAD
titulo: Una versión nueva espera unos días antes de entrar y toda dependencia nueva se verifica
tipo: revision
herramienta: pip index + API JSON de PyPI + revisión de configuración de actualizaciones
entorno: codigo
destructivo: no
owasp: A03:2025
asvs: V15.2.4
cwe: CWE-829
activo: V8, V15
owasp_agentes: ASI04
---

## Objetivo

Dos controles contra paquetes maliciosos. Primero, una versión recién publicada
no entra de inmediato: queda unos días en espera, para que la comunidad detecte
una publicación comprometida, salvo cuando se trata de un parche de seguridad.
Segundo, un paquete que se suma por primera vez se verifica antes: que exista de
verdad, que sea el que se quiere y de quién es. Esto último importa porque un
agente de código puede sugerir un nombre que no existe y alguien lo registra para
dárselo a quien lo escriba sin mirar.

## Cómo se corre

1. Revisar cómo se proponen las actualizaciones (bot, script o a mano) y si hay una
   espera mínima configurada. En pip la herramienta es `--uploaded-prior-to` y en
   uv `exclude-newer`; si se usa otra, documentar el equivalente.
2. Confirmar que existe una vía rápida para parches de seguridad que saltea la
   espera, con aprobación explícita y registro.
3. Tomar las dependencias que entraron en los últimos 90 días (historial del archivo
   de requisitos) y, para cada una, consultar `https://pypi.org/pypi/<paquete>/json`
   y anotar: fecha de primera publicación, cantidad de versiones, responsables del
   proyecto y enlace al repositorio.
4. Verificar que el repositorio enlazado existe, es el esperado y tiene actividad.
5. Comprobar que el procedimiento de alta de una dependencia (guía de contribución
   o instrucciones a los agentes) pide ese chequeo antes de agregarla.
6. Armar un caso con un nombre inventado y con otro de una letra de distancia de uno
   real: el procedimiento tiene que detectar que no existe o que no es el esperado.

## Resultado esperado

`paso` si hay espera configurada, vía rápida para parches, evidencia del chequeo en
las dependencias recientes y el caso de nombre falso se detecta. Una dependencia
nueva sin verificar de origen, o ninguna espera, abre hallazgo.

## Notas

No detecta un paquete legítimo que se vuelve malicioso después de la espera, ni uno
con historial largo y comprometido. Complementa CAD-01 (contenido fijado) y CAD-02.
