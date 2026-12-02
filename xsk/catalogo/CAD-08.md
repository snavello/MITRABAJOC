---
id: CAD-08
eje: CAD
titulo: La configuración de los agentes de código está revisada y fijada con huella
tipo: revision
herramienta: revisión de la configuración de los agentes + sha256sum
entorno: codigo
destructivo: no
owasp: A03:2025
asvs: V15.1.4
cwe: CWE-1357
activo: V15, V8
owasp_agentes: ASI04
---

## Objetivo

Que el código no lo escriban agentes con poderes que nadie revisó. Lo que se
versiona junto al repositorio (permisos, hooks, servidores MCP, skills, agentes
auxiliares, memoria del proyecto) se ejecuta con los permisos de quien abre la
carpeta. Un archivo cambiado ahí es ejecución de comandos en la máquina de cada
desarrollador, y una skill de terceros es una instrucción que un agente obedece.

## Cómo se corre

1. Listar todos los archivos de configuración de los agentes: archivos de
   configuración compartida y local, hooks, definiciones de servidores MCP,
   skills y agentes auxiliares, y los comandos que registran.
2. Permisos: listar reglas de permiso y de denegación. Observación si hay comodines
   amplios (ejecución arbitraria de comandos, escritura fuera del proyecto, acceso
   a red sin límite) y si no se niega la lectura de archivos con secretos.
3. Hooks: leer cada script que se ejecuta automáticamente. Comprobar que no
   descarga ni ejecuta nada remoto, no envía datos afuera y que su efecto es el
   documentado.
4. MCP y herramientas: para cada servidor, su origen, quién lo mantiene, si está
   fijado a una versión, y si permite escritura o solo lectura.
5. Skills y agentes de terceros: origen y commit al que están fijados, y que
   existe un registro de huellas (`sha256sum` de cada archivo) que un test compara.
   Leer su contenido buscando instrucciones que pidan ejecutar comandos, enviar
   datos o ignorar reglas del proyecto.
6. Verificar que los cambios en esta configuración exigen revisión de un dueño
   (CAD-05) y que la revisión incluye abrir cada archivo modificado.

## Resultado esperado

`paso` si cada pieza tiene origen conocido, está fijada con huella verificable y
sus permisos son los mínimos que el trabajo necesita. Un hook que ejecuta algo
no revisado, una skill sin origen o sin huella, o permisos amplios sin
justificación abre hallazgo.

## Notas

No prueba el comportamiento de un agente de desarrollo ante una instrucción escondida en un
documento (IA-02 a IA-04 tratan de los usos de IA de la aplicación, no de los agentes que la
escriben). Sirve también como línea de base para detectar cambios. El requisito de ASVS
elegido (V15.1.4, componentes riesgosos documentados) es el más cercano: ASVS no trata la
configuración de agentes de código.
