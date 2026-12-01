---
id: CAD-01
eje: CAD
titulo: Toda dependencia, directa o transitiva, está fijada y con hash
tipo: estatico
herramienta: pip install --require-hashes --dry-run + revisión de requirements
entorno: codigo
destructivo: no
owasp: A03:2025
asvs: V15.2.4
cwe: CWE-494
activo: V8, V15
---

## Objetivo

Que lo que se instala en el CI, en el hosting y en la PC de quien desarrolla sea
exactamente lo que se revisó: cada paquete, también los que traen otros
paquetes, con versión exacta y con el hash de cada archivo. Un paquete publicado
de nuevo con otro contenido, o un espejo comprometido, tiene que fallar al
instalar en vez de entrar en silencio. La procedencia firmada de un paquete no
alcanza como garantía de que sea bueno: el hash fija el contenido, no lo juzga.

## Cómo se corre

1. Listar los archivos de requisitos (`requirements*.txt` y cualquier lockfile) y
   los comandos de instalación de los workflows, de la configuración de despliegue
   y de los scripts de arranque de los agentes.
2. Contar las líneas de paquete que no tienen `==` exacto y las que no llevan
   `--hash=sha256:`. Una dependencia declarada abierta (`>=`, `~=`, sin versión)
   es observación.
3. En un entorno virtual limpio, correr
   `pip install --require-hashes --dry-run -r <archivo>`. Tiene que resolver sin
   pedir nada que no figure en el archivo.
4. Comparar el árbol real (`pip install --dry-run --report` sobre el archivo de
   entrada) contra el archivo con hashes: ningún paquete transitivo puede faltar.
5. Confirmar que todos los lugares que instalan usan el archivo con hashes, y que
   ninguno agrega `--no-deps`, `--index-url` o `--extra-index-url` sin justificar.

## Resultado esperado

`paso` si todo paquete del árbol completo está con versión exacta y hash, y todos
los caminos de instalación lo usan. Una dependencia sin hash, un transitivo que
no está en el archivo o un camino de instalación que lo saltea abre hallazgo.

## Notas

No dice que el contenido sea inocuo, solo que no cambió. Los avisos de
vulnerabilidades son CAD-02, la espera de versiones nuevas CAD-03. No cubre el
JavaScript vendoreado (CAD-09) ni los binarios del sistema (CAD-10).
