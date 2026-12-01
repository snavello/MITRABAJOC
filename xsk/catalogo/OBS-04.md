---
id: OBS-04
eje: OBS
titulo: Hay un runbook de incidente y se ensayó
tipo: manual
herramienta: revisión documental + simulacro de mesa
entorno: codigo
destructivo: no
owasp: A09:2025
asvs: V16.1.1
cwe: CWE-778
activo: V3, V1, V13
---

## Objetivo

Que cuando ocurra un incidente (credencial filtrada, cuenta tomada, fuga de
datos, caída prolongada, abuso de IA) el equipo sepa quién decide, qué se corta
primero, a quién se avisa y en cuánto tiempo, y que ese procedimiento haya
sido ensayado y no solo escrito.

## Cómo se corre

1. Verificar que existe un runbook con estas partes: roles y suplentes,
   cómo se declara un incidente, qué se contiene primero (rotar claves, cortar
   un ingreso, apagar un uso de IA, aislar el entorno), cómo se preserva
   evidencia, cómo se avisa al sindicato afectado y a las personas, y cómo se
   cierra con una revisión posterior.
2. Verificar que cada paso nombra el lugar donde se ejecuta (consola del
   hosting, perímetro, proveedor de IA) y quién tiene acceso a él, incluido
   cuando el responsable principal no está.
3. Hacer un simulacro de mesa con un escenario por ensayo, rotando entre
   los de arriba, midiendo tiempo hasta detectar, contener y avisar.
4. Registrar fecha, participantes, lo que se trabó y las correcciones al
   documento; repetir al menos una vez al año y tras cada cambio grande de
   infraestructura.
5. Confirmar que existe una vía de contacto fuera de la app para el equipo.

## Resultado esperado

`paso` si el runbook está completo, el último ensayo tiene menos de un año y
sus correcciones se aplicaron. Que falte el documento o el ensayo abre un
hallazgo.

## Notas

No se ejecuta nada contra ningún entorno. Se apoya en la regla de
confidencialidad: el runbook concreto vive fuera del repositorio público y
acá solo se verifica que exista y esté ensayado. Ligado a LEY-04. ASVS 5.0 no trata la respuesta a incidentes; el requisito elegido (V16.1.1, inventario del registro de eventos de cada capa) es el más cercano. ASVS 5.0 no trata la respuesta a incidentes; el requisito elegido (V16.1.1, inventario del registro de eventos de cada capa) es el más cercano.
