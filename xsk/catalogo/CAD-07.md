---
id: CAD-07
eje: CAD
titulo: Los secretos se pueden rotar: inventario con dueño y un ensayo hecho
tipo: manual
herramienta: revisión del inventario + ensayo de rotación asistido
entorno: local
destructivo: si
owasp: A02:2025
asvs: V13.3.4
cwe: CWE-324
activo: V8, V13, V15
---

## Objetivo

Que cuando un secreto se filtre, o cuando un proveedor informe un incidente sobre
las variables que guarda, rotarlo sea un procedimiento conocido y ya ensayado, no
una improvisación con el sistema caído. Hay antecedentes reales de proveedores
de plataforma que informaron acceso a variables de entorno de clientes y
recomendaron rotar todas las claves.

## Cómo se corre

1. Revisar que existe un inventario de todos los secretos del sistema (variables
   del hosting, secretos del CI, claves de proveedores de IA, pagos, mail, avisos,
   identidad, base de datos, copias de respaldo, token del repositorio) con:
   nombre, qué protege, dónde vive, dueño, fecha de creación, frecuencia de rotación
   y pasos exactos para cambiarlo.
2. Verificar que ningún valor está en el inventario ni en el repositorio: solo
   nombres. Correr un escáner de secretos (`gitleaks detect`) sobre el historial.
3. Comprobar si hay secretos con vencimiento propio y que esa fecha está cargada
   en una alerta que le llegue a alguien.
4. Ensayo, en un entorno local (nunca en Pruebas ni en Demo): rotar la clave que
   firma las sesiones y una clave de un tercero con una de prueba; medir cuánto
   tarda, qué se corta (sesiones, pases, tokens firmados, avisos programados) y
   confirmar que lo cortado vuelve a la normalidad siguiendo solo el procedimiento.
5. Verificar que existe el procedimiento de rotación de emergencia de todas las
   claves a la vez, con orden y tiempo estimado, y la fecha del último ensayo.

## Resultado esperado

`paso` si el inventario está completo con dueños, hay un ensayo registrado de los
últimos 12 meses con tiempos, y la rotación de emergencia está escrita. Un secreto
sin dueño o sin procedimiento, o ningún ensayo, abre hallazgo.

## Notas

El ensayo escribe en la base local y deja sin sesión a los usuarios locales: por eso
es destructivo. No rota secretos reales. Dónde se guardan es DAT-06 y quién tiene
acceso es CAD-06.
