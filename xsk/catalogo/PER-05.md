---
id: PER-05
eje: PER
titulo: Límite de pedidos en el borde, coherente con los frenos de la app
tipo: configuracion
herramienta: API de Cloudflare (lectura) + revisión de código
entorno: demo
destructivo: no
owasp: A06:2025
asvs: V2.4.1
cwe: CWE-770
activo: V4, V6
salida: si
---

## Objetivo

Que el límite de pedidos del perímetro exista, esté sobre las rutas correctas y no contradiga los frenos de la propia aplicación: si el borde corta antes que el freno de la app, la app deja de ver los intentos; si el borde es más laxo, el freno de la app sigue siendo la única defensa.

## Cómo se corre

1. Por API de Cloudflare, el endpoint que lista las reglas de límite de pedidos de la zona: expresión, característica de conteo (por IP u otra), umbral, período y acción. La documentación confirma que el plan gratuito admite una regla, por IP, con período de 10 segundos; verificar en la documentación vigente del proveedor si cambió.
2. En el código, listar los frenos de la aplicación: nombre, ruta, umbral, ventana y respuesta (los de los cuatro ingresos, el PIN, el registro, la recuperación de clave, los asistentes de IA, la consulta del convenio, la verificación pública de credenciales).
3. Armar una tabla: ruta, límite del borde, límite de la app. Marcar las rutas sin límite en ninguno de los dos y las que tienen uno solo.
4. Verificar que el código de respuesta al exceder (429) lo entiende el front y que una ráfaga legítima de un afiliado (un lector que sube un PDF y consulta varias veces) no supera el umbral.
5. Verificar que `/healthz` y los webhooks de terceros no quedan bajo el límite del borde.

## Resultado esperado

`paso` si toda ruta sensible tiene al menos un límite, las dos capas no se contradicen y el tráfico legítimo de referencia queda por debajo. Una ruta sin ningún límite, un umbral del borde que impida usar la app, o un webhook limitado abren hallazgo.

## Notas

No genera carga: la prueba de que el límite dispara es de DIS-01 (destructivo, entorno descartable). Una sola regla por IP puede castigar a quienes comparten salida (sedes del sindicato): dejar constancia de la decisión.
