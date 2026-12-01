---
id: DIS-05
eje: DIS
titulo: La caída de un tercero degrada, no tumba
tipo: revision
herramienta: revisión de código + lectura de mapa de servicios
entorno: local
destructivo: no
owasp: A10:2025
asvs: V16.5.2
cwe: CWE-755
activo: V4, V10, V2
---

## Objetivo

Que cuando falle un proveedor externo (Anthropic, Resend, Sentry, Grafana, MercadoPago, Google, Telegram, el proveedor de verificación de identidad, las API de georreferenciación) la aplicación siga atendiendo lo que no depende de él, con un mensaje claro para lo que sí, sin 500, sin colgar workers y sin perder datos ya aceptados (por ejemplo un pago).

## Cómo se corre

1. Con el mapa funcional del proyecto, listar cada servicio externo y qué funcionalidades dependen de él. Para cada uno, anotar si es camino crítico (ingreso, pago) o accesorio (avisos, métricas).
2. Revisar la llamada de cada uno: tiempo máximo de conexión y de lectura definidos, reintentos acotados, qué excepción se atrapa y qué responde la ruta. Una llamada sin tiempo máximo es un hallazgo candidato.
3. Para los accesorios (Sentry, Telegram, Grafana, mail), confirmar que un fallo se traga con registro y nunca rompe la ruta que lo invocó, ni al arrancar la aplicación.
4. Para los críticos: la lectura de documentos con IA, los asistentes y la consulta del convenio deben devolver un error propio con código y un texto que no culpe al usuario; el ingreso con Google caído debe dejar entrar con clave; el cobro debe dejar la reserva en un estado recuperable y reconciliarse cuando el webhook llegue tarde.
5. Revisar los cupos y las colas que protegen al proceso mientras un tercero tarda (cupo de lecturas simultáneas, tope de espera, respuesta 503 con código).
6. Cruzar con la prueba dinámica: simular la caída apuntando la variable de URL o clave del servicio a un destino que falla, en el entorno local, y registrar qué pantallas siguen funcionando.

## Resultado esperado

`paso` si para cada tercero existe un camino degradado documentado y verificado: tiempo máximo, error propio, ningún 500 y ninguna pérdida de datos aceptados. Un tercero accesorio que puede tumbar una ruta crítica, o una llamada sin tiempo máximo, abre hallazgo.

## Notas

Es revisión de código: la parte que necesita romper o saturar (apagar un proveedor, simular lentitud sostenida) corresponde a DIS-01 y DIS-02, destructivos, en el entorno local o el descartable. No prueba la reacción del proveedor ante exceso de uso (límites propios del tercero).
