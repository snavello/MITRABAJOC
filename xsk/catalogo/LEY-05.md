---
id: LEY-05
eje: LEY
titulo: El afiliado debe saber cuándo y cómo se usa IA con sus datos
tipo: manual
herramienta: revisión de pantallas y textos + decisión de SDN
entorno: local
destructivo: no
owasp: -
asvs: V14.1.1
cwe: CWE-359
activo: V1, V12
---

## Objetivo

Que la persona sepa, antes de usarlo, qué usos de IA tiene la plataforma (lectura
de recibos y comprobantes, consultas sobre el convenio, asistentes del panel,
verificación de identidad), qué datos se envían, a qué proveedor, si hay una
decisión automatizada y cómo pedir revisión humana. Se toma como referencia
la guía de la AAIP sobre transparencia y protección de datos para una IA
responsable (septiembre de 2024) y los estándares iberoamericanos sobre IA y
datos personales aprobados el 2026-11-12; la medida en que obligan, a
confirmar con asesoría legal.

## Cómo se corre

1. Recorrer cada pantalla del afiliado, del panel y de la empresa donde
   interviene una IA y anotar qué se le dice a la persona en ese punto.
2. Comparar con el mapa real de datos que sale a cada proveedor (IA-07): lo
   que se dice tiene que coincidir con lo que se envía, incluido qué se tapa
   antes de enviar y que el tapado es de mejor esfuerzo.
3. Revisar el disclaimer por sindicato (R6): menciona el uso de IA, el
   proveedor, la conservación y que el resultado es una ayuda y no un dictamen.
4. Confirmar el canal para pedir revisión de un resultado (recibo con
   diferencia, respuesta sobre el convenio) y la identificación clara de un
   texto generado.
5. Si cambia un modelo o un proveedor, ver que el texto se actualice.

## Resultado esperado

`paso` si cada uso de IA tiene aviso claro, coincidente con lo enviado, y hay
camino de revisión humana. Un uso sin aviso o un aviso que promete más de lo
que se hace abre un hallazgo LEY con dueño SDN.

## Notas

No evalúa la calidad de las respuestas (IA-03 e IA-10). Los alcances legales
exactos, a confirmar con asesoría legal. ASVS 5.0 no trata la transparencia sobre el uso de IA; el requisito elegido (V14.1.1, clasificar los datos sensibles) es el más cercano.
