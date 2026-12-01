---
id: ENT-07
eje: ENT
titulo: El webhook de pagos valida firma, rechaza repeticiones y es idempotente
tipo: dinamico
herramienta: httpx desde Code contra el modo simulado
entorno: local
destructivo: si
owasp: A08:2025
asvs: V4.1.5
cwe: CWE-345
activo: V10, V2
---

## Objetivo

Que la única forma de marcar un pago como cobrado sea una notificación auténtica
del proveedor, y que repetirla, retrasarla, reordenarla o adulterarla no cambie el
resultado. Una ruta pública que mueve dinero y cupos es un blanco directo: falsificar
una notificación equivale a obtener entradas sin pagar.

## Cómo se corre

1. Revisar el código del webhook: qué cabecera de firma se exige, con qué algoritmo y
   secreto se valida, y qué pasa si el secreto no está configurado (tiene que fallar
   cerrado, no aceptar).
2. Con la app local y el cobro en modo simulado, generar una notificación válida
   y mandar cinco variantes: sin cabecera de firma; con firma de otro cuerpo; con el
   cuerpo alterado un carácter; con la marca de tiempo vieja (si el esquema la
   incluye); con un identificador de pago distinto al que firma la cabecera.
3. Repetir la notificación válida diez veces seguidas y, después, en paralelo. Contar
   cuántas veces cambia el estado, descuenta cupo o envía algo.
4. Mandar una notificación válida por un pago aprobado con monto distinto al de la
   reserva, otra por una reserva inexistente, y otra por una vencida o anulada.
   Verificar que el comportamiento está definido y que nunca se pierde un pago legítimo.
5. Comparar el estado de la base antes y después de cada caso y buscar que la
   respuesta no revele si el pago existe.
6. Verificar que el cuerpo del pedido se consulta de nuevo al proveedor o se confirma
   con su API antes de dar el pago por bueno, y que la comparación de la firma es
   en tiempo constante.

## Resultado esperado

`paso` si toda notificación sin firma válida se rechaza sin tocar la base, la
repetida es inocua y las condiciones de borde tienen un resultado definido y
registrado. Cualquier cambio de estado con firma inválida, o dos efectos por una
misma notificación, abre hallazgo.

## Notas

Usa el modo simulado: no habla con el proveedor real. No prueba la seguridad de la
cuenta del proveedor ni las credenciales de cobro (CAD-06 y DAT-06). Escribe en la
base local.
