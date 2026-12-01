---
id: AUT-07
eje: AUT
titulo: El alcance de seccional debe imponerse en el servidor en toda lectura y escritura
tipo: dinamico
herramienta: httpx desde Code + lectura dirigida
entorno: local
destructivo: si
owasp: A01:2025
asvs: V8.2.2
cwe: CWE-639
activo: V3, V1, V7
---

## Objetivo

Que un Admin de Seccional y un usuario de área vean y toquen solo lo de su
seccional, en el padrón, trámites, notificaciones, reportes, encuestas,
listas, noticias, beneficios, empleadores, el Panel Sindical y el Asistente.
La regla se impone en la consulta, no en la pantalla ni en un filtro que
manda el cliente.

## Cómo se corre

1. En local, con la demo y el lote cargados, tomar un Super Admin, un Admin de
   Seccional, un usuario de área acotado y uno de alcance general.
2. Recorrer todas las rutas `/admin/*` clasificadas por la red de pruebas de
   alcance y, con el usuario acotado, pedir recursos de otra seccional por
   id, por búsqueda, por exportación CSV y por los detalles del modal «Ver».
3. Probar escritura sobre lo ajeno: editar, borrar, publicar, duplicar,
   cambiar de seccional un afiliado, dar de alta fuera del alcance, cargar
   planillas con filas de otra seccional.
4. Mandar parámetros de filtro con otra seccional o vacíos y comprobar que el
   servidor los reduce al alcance.
5. Cambiar el alcance de una cuenta (área o seccional) y verificar que rige en
   el pedido siguiente. Probar el Asistente con preguntas que apunten a otra
   seccional.
6. Revisar que un id ajeno devuelva lo mismo que un id inexistente y que el
   catálogo de filtros no liste seccionales fuera del alcance.

## Resultado esperado

`paso` si ninguna lectura devuelve filas ajenas, ninguna escritura las toca y
los selectores no ofrecen lo que el servidor descartaría. Una fila ajena
visible o modificable abre un hallazgo Alto.

## Notas

Complementa AUT-04 (rutas de admin). No cubre el aislamiento entre sindicatos:
es de AUT-03. Escribe datos: solo en local.
