---
id: LEY-04
eje: LEY
titulo: Debe existir un procedimiento de notificación de incidentes con datos personales
tipo: manual
herramienta: documento + simulacro con SDN
entorno: codigo
destructivo: no
owasp: -
asvs: V16.3.3
cwe: CWE-359
activo: V3, V1
---

## Objetivo

Que ante una filtración o acceso indebido haya un procedimiento escrito, con
responsable, plazos y plantillas, para avisar al sindicato responsable de la
base (R4) y, si corresponde, a las personas afectadas y a la autoridad. Es
la parte legal de R9: quién avisa al sindicato y en cuánto tiempo.

## Cómo se corre

1. Redactar con SDN el procedimiento: cómo se declara un incidente, quién
   decide, cómo se contiene y preserva evidencia, y los plazos internos.
2. Definir el aviso al sindicato (qué dice, por qué canal, en cuántas horas) y
   el contrato de encargado (LEY-02) que lo obliga.
3. Consultar con asesoría legal si hay obligación de notificar a la AAIP o a
   las personas. En lo revisado de la AAIP no se halló una obligación de
   notificar incidentes: la Resolución 47/2018 trae medidas «recomendadas».
   Cualquier otra afirmación queda a confirmar con asesoría legal.
4. Verificar que el procedimiento cuelga de las alertas y del runbook de
   incidente (OBS-02 y OBS-04) y que los datos de contacto estén vigentes.
5. Hacer un simulacro de mesa con un caso (exportación de un padrón, clave de
   proveedor filtrada) y registrar tiempos y huecos.

## Resultado esperado

`paso` si el procedimiento existe, está firmado, se ensayó y sus contactos
funcionan. Sin documento, sin responsable o sin simulacro abre un hallazgo LEY
con dueño SDN.

## Notas

No prueba la detección técnica (eso es OBS). La parte legal es a confirmar con
asesoría; este test no es consejo jurídico. ASVS 5.0 no trata la notificación de incidentes; el requisito elegido (V16.3.3, registro de eventos de seguridad) es el más cercano.
