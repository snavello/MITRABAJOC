---
id: LEY-07
eje: LEY
titulo: Los datos biométricos deben tratarse como sensibles y con base legal propia
tipo: manual
herramienta: revisión del flujo + decisión de SDN
entorno: codigo
destructivo: no
owasp: -
asvs: V14.1.2
cwe: CWE-359
activo: V12
---

## Objetivo

Que la verificación de identidad con selfie, documento y prueba de vida se
trate como tratamiento de datos de alto riesgo: finalidad acotada, base legal,
consentimiento informado y específico, proveedor contratado y política de no
conservación, antes de salir de la etapa de pruebas internas.

## Cómo se corre

1. Describir el flujo completo en un diagrama: qué se captura, qué va al
   tercero, qué vuelve, qué se guarda (DAT-07) y quién decide con el resultado.
2. Con asesoría legal, confirmar la clasificación del dato biométrico bajo la
   Ley 25.326 y las normas de la AAIP, y la necesidad de registrar la base o
   hacer una evaluación de impacto. No se asume ninguna: queda como pendiente
   a confirmar.
3. Redactar el texto de consentimiento y verificar que sea previo, separado de
   los términos generales y revocable, y que negarse no impida el servicio
   cuando exista otra vía (presencial, delegado).
4. Revisar el contrato con el proveedor: conservación, entrenamiento, país,
   subencargados, borrado a pedido, y que la cuenta use el modo de no
   conservación.
5. Confirmar que una aprobación automática nunca es definitiva: pasa por una
   persona del sindicato, con camino de apelación y tasa de rechazo
   injustificado medida.

## Resultado esperado

`paso` si la base legal, el consentimiento y el contrato están firmados antes
de usar la herramienta con una persona real. Usarla con datos reales sin eso
abre un hallazgo LEY con dueño SDN que bloquea esa función.

## Notas

No mide la exactitud del proveedor ni sesgos del reconocimiento facial. Los
alcances legales, a confirmar con asesoría legal.
