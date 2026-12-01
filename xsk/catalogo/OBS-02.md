---
id: OBS-02
eje: OBS
titulo: Un ataque en curso se ve y avisa
tipo: dinamico
herramienta: simulacro local + revisión de alertas de Grafana y Sentry
entorno: local
destructivo: si
owasp: A09:2025
asvs: V16.3.3
cwe: CWE-778
activo: V3, V1, V6
---

## Objetivo

Que los comportamientos de abuso típicos dejen una señal que alguien ve y que
dispare un aviso: muchos ingresos fallidos, muchos 403 o 404, pico de pedidos a
rutas que gastan IA, enumeración de identificadores y errores 5xx repetidos.

## Cómo se corre

1. Listar las señales que el stack externo puede ver (alertas, métricas,
   errores) y las que la app emite como registro estructurado.
2. En el entorno local, con la salida de métricas y registros apuntada a una
   instancia de prueba o a un archivo, generar cada comportamiento con un
   script acotado: ráfaga de ingresos fallidos, barrido de identificadores
   ajenos, ráfaga a la ruta de lectura, errores forzados.
3. Verificar que cada comportamiento produce un registro con quién, qué, desde
   dónde y cuándo, sin cuerpos ni datos personales.
4. Por la API de configuración de solo lectura (Grafana, Sentry), verificar que
   existe una regla de alerta por cada comportamiento, con umbral, canal
   y destinatario, y que el aviso llega a una persona con guardia.
5. Medir el tiempo entre el comienzo del comportamiento y el aviso.

## Resultado esperado

`paso` si cada comportamiento deja rastro y existe una alerta con destinatario
y tiempo de aviso aceptable. Un comportamiento sin rastro o sin alerta abre un
hallazgo.

## Notas

No ataca Pruebas ni Demo: la generación es local y la lectura de la
configuración del stack es de solo lectura. Se apoya en OBS-01 y en PER-05.
