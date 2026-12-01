---
id: OBS-05
eje: OBS
titulo: Alguien se entera cuando sale un aviso del stack
tipo: configuracion
herramienta: lectura de configuración de Grafana, Sentry y Telegram + aviso de prueba
entorno: pruebas
destructivo: no
owasp: A09:2025
asvs: V16.4.3
cwe: CWE-778
activo: V3, V6, V13
---

## Objetivo

Que cada aviso del stack de observabilidad llegue a una persona concreta y no
quede en un buzón sin leer: alertas de Grafana, errores de Sentry, avisos por
Telegram y vencimientos de claves y certificados. Un aviso que nadie recibe es
lo mismo que no tener alerta.

## Cómo se corre

1. Por las API de solo lectura de cada servicio, listar los puntos de contacto
   y las políticas de notificación, y para cada uno anotar el canal, el
   destinatario y si la dirección o el chat siguen vigentes.
2. Verificar que existe más de un canal independiente para lo crítico y
   que ninguno depende de una sola persona o de una sola cuenta personal.
3. Pedir el aviso de prueba que ofrece cada servicio y comprobar con quien
   corresponde que llegó y en cuánto tiempo; registrar el resultado.
4. Verificar que hay alerta sobre la propia cadena de avisos: colector sin
   datos, canal que falla, token por vencer y servicio mudo.
5. Confirmar la repetición mientras no se atienda y que el aviso de la
   plataforma de pruebas no se confunde con uno de un entorno real.

## Resultado esperado

`paso` si cada alerta tiene destinatario vigente, hay doble canal para lo
crítico, el aviso de prueba llegó y hay alerta sobre la cadena misma. Un
destinatario ausente, un canal caído o una cadena sin vigilar abre un hallazgo.

## Notas

Solo lectura y avisos de prueba: no dispara incidentes reales. Complementa
OBS-01 y OBS-02 y la tabla de vencimientos de la observabilidad.
