---
id: LEY-03
eje: LEY
titulo: Cada proveedor que recibe datos personales debe tener contrato y condición de transferencia documentados
tipo: manual
herramienta: matriz de proveedores + decisión de SDN
entorno: codigo
destructivo: no
owasp: -
asvs: V14.2.3
cwe: CWE-359
activo: V3, V12, V1, V13
---

## Objetivo

Que exista una matriz de todo tercero al que sale un dato personal o
sensible, con qué dato, para qué, bajo qué contrato de encargado y con qué
régimen de transferencia internacional. Un proveedor sin fila no puede
recibir datos.

## Cómo se corre

1. Armar la lista desde el mapa funcional y la configuración: proveedores de
   lectura de recibos y de consultas (IA), de laboratorio de modelos, de
   verificación de identidad, de mail, de cobro, de avisos, de errores, de
   métricas y de hosting y perímetro.
2. Por cada uno, completar: dato que recibe (el real, mirado con DAT-04 e
   IA-07), país de tratamiento, si es encargado de Colm3na o del sindicato,
   contrato o términos aceptados (con fecha y quién firma), si entrena con
   los datos, cuánto los conserva y cómo se pide el borrado.
3. Anotar la base de la transferencia a cada país. Las reglas de transferencia
   internacional vigentes de la Ley 25.326 y de la AAIP, y si algún proyecto de
   reforma cambia algo, están a confirmar con asesoría legal: no se asumen.
4. Cruzar la matriz con el contrato de encargado entre sindicato y Colm3na
   (LEY-02): lo que Colm3na subcontrata tiene que estar autorizado ahí.
5. Registrar quién revisa la matriz y con qué frecuencia.

## Resultado esperado

`paso` si todo proveedor con datos personales tiene fila completa, firmada por
SDN y revisada en la fecha. Falta de contrato, de país o de condición de
conservación abre un hallazgo LEY con dueño SDN; un proveedor con datos
reales y sin fila bloquea producción.

## Notas

Es un documento, no una prueba técnica. Un contrato firmado no asegura el
cumplimiento del proveedor. ASVS 5.0 no trata contratos ni transferencias; el requisito elegido (V14.2.3, datos sensibles hacia terceros) es el más cercano.
