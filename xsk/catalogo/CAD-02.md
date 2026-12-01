---
id: CAD-02
eje: CAD
titulo: La auditoría de avisos frena el PR y además corre todos los días
tipo: configuracion
herramienta: pip-audit + revisión de workflows + gh api (solo lectura)
entorno: pruebas
destructivo: no
owasp: A03:2025
asvs: V15.1.1
cwe: CWE-1104
activo: V8, V15
salida: si
---

## Objetivo

Que un aviso nuevo sobre una dependencia no dependa de que alguien se acuerde de
mirar. Dos disparadores distintos: en cada PR, para frenar la entrada de algo
con aviso; y todos los días sobre `main`, porque un aviso aparece sin que el
código cambie. Cada excepción tiene que estar escrita, con motivo y vencimiento.

## Cómo se corre

1. En los workflows, ubicar el paso que corre `pip-audit` (o equivalente) y
   verificar que su fallo hace fallar el job (sin `continue-on-error` ni `|| true`).
2. Verificar que el job es requisito de la protección de la rama (se cruza con
   CAD-05): un job que falla pero no es obligatorio no frena nada.
3. Buscar un disparador `schedule` que ejecute la misma auditoría al menos una vez
   por día, y confirmar con `gh api repos/{repo}/actions/workflows/{id}/runs` que
   las corridas programadas realmente ocurrieron en los últimos 7 días.
4. Revisar la lista de excepciones: cada una con identificador del aviso, motivo,
   dueño y fecha de vencimiento. Una excepción vencida o sin fecha es observación.
5. Comprobar que la herramienta está fijada a una versión y que audita el archivo
   con hashes completo, transitivas incluidas.
6. En local, correr `pip-audit -r <archivo>` y comparar el resultado con lo que
   dice el CI: tienen que coincidir.

## Resultado esperado

`paso` si el PR no entra con un aviso sin excepción vigente, la corrida diaria
existe y deja evidencia, y el resultado local coincide con el del CI. Que
la auditoría exista pero no frene, o que no corra sola, abre hallazgo.

## Notas

No juzga si el aviso es explotable en este sistema (eso lo hace la clasificación).
Un aviso que la base de datos de vulnerabilidades todavía no publicó no se ve acá.
La respuesta al aviso, con plazos, es OBS-05.
