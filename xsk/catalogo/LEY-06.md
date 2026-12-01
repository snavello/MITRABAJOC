---
id: LEY-06
eje: LEY
titulo: Debe haber retención definida y borrado efectivo, incluida la baja de un afiliado
tipo: manual
herramienta: política de retención + prueba de borrado con SDN
entorno: local
destructivo: si
owasp: -
asvs: V14.2.7
cwe: CWE-359
activo: V1, V3, V11
---

## Objetivo

Dar a R5 una tabla de plazos y un borrado que de verdad se cumpla: qué se
conserva y cuánto (recibos, comprobantes, trámites cerrados, cuentas de
desafiliados, archivos de la mesa de implementación, ensayos de herramientas,
copias de seguridad) y cómo se atiende un pedido de supresión.

## Cómo se corre

1. Armar con SDN la tabla de retención a partir del mapa de datos (LEY-01),
   con base y plazo por categoría, y con quién la aprueba. Los plazos legales
   a confirmar con asesoría legal.
2. Verificar que cada tabla del mapa tenga o un plazo o una justificación para
   no tenerlo, y que exista el mecanismo (tarea programada o procedimiento
   manual) con su dueño.
3. Elegir una persona de la demo cargada en el entorno local y ejecutar un pedido
   de supresión de punta a punta; después buscar su CUIL y su nombre en todas
   las tablas (el inventario de identificadores lo lista) y en las copias.
4. Anotar qué queda y por qué: bitácoras, constancias, copias. Definir cuándo
   desaparece de los respaldos y cómo se evita restaurarlo.
5. Verificar que la baja de un sindicato y un cambio de proveedor también
   borran, y quién lo prueba.

## Resultado esperado

`paso` si hay tabla aprobada, mecanismo con dueño y una supresión de ensayo que
no deja rastro identificable más allá de lo justificado. Sin tabla o con
restos no justificados abre un hallazgo LEY con dueño SDN.

## Notas

El ensayo se hace con datos de prueba, nunca con los reales. No cubre el
derecho de acceso de la persona; el consentimiento y el contrato de encargado
están en LEY-02.
