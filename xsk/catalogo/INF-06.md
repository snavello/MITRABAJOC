---
id: INF-06
eje: INF
titulo: Claves del hosting de alcance fino
tipo: configuracion
herramienta: API de Render (lectura) + revisión
entorno: demo
destructivo: no
owasp: A02:2025
asvs: V13.3.2
cwe: CWE-250
activo: V8, V13, V15
---

## Objetivo

Que las claves de API del hosting que usan el CI, los colectores de métricas y los asistentes tengan el alcance mínimo. Render publicó el 2026-11-18 las claves de alcance fino (atadas a un workspace, con permisos por recurso: lectura o escritura) y aclaró que las anteriores conservan el acceso completo: una clave antigua en un secreto del CI sigue pudiendo borrar servicios y bases.

## Cómo se corre

1. Listar quién tiene claves de API en la cuenta del hosting y cuáles están en uso: desde la consola (sección de claves de la cuenta) y, donde la API lo permita, por el endpoint de lectura de claves. Verificar en la documentación vigente del proveedor qué se puede leer por API.
2. Inventariar dónde está cada clave: secretos del CI, variables del propio servicio, `.env` de las máquinas, herramientas internas (colector de métricas, aplicación de planes, XSII). Cada una debe figurar con dueño y uso.
3. Para cada clave: ¿es de alcance fino o anterior? Las anteriores tienen acceso completo. Revisar qué permisos tiene la fina (solo lectura donde alcanza; escritura acotada al servicio que necesita).
4. Ningún token de acceso completo en el CI de un repositorio público. Los colectores que solo leen métricas deben tener una clave de solo lectura sobre los recursos que consultan.
5. Verificar con una llamada de lectura que una clave de solo lectura recibe rechazo en una operación de escritura inofensiva (por ejemplo, la que actualiza una etiqueta inexistente): la prueba debe fallar con 403.
6. Anotar fecha de creación y de rotación de cada clave: sirve de base para CAD-07.

## Resultado esperado

`paso` si todas las claves del hosting son de alcance fino, con permisos por recurso mínimos, con dueño y uso conocidos, y ninguna clave de acceso completo en lugares compartidos. Cada clave anterior en uso, sin justificación escrita, abre hallazgo.

## Notas

No prueba el contenido de las variables del servicio ni su rotación (CAD-07). La prueba de escritura rechazada del paso 5 no debe hacerse con ninguna operación que cambie un recurso real; si no existe una operación inofensiva, se deja como `manual`.
