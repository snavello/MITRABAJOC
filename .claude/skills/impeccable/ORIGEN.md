# De dónde sale esta skill

Esta carpeta es copia **textual** de la skill `impeccable` de Paul Bakaus
(impeccable.style): "design guidance for AI coding agents", una skill con 24
comandos (`/impeccable audit|critique|polish|animate|typeset|layout|...`),
cuatro subagentes (en `.claude/agents/impeccable-*.md`) y un detector de
anti-patrones de diseño que corre en un binario aparte. No se edita acá: si
algo no aplica al proyecto, se dice en la skill propia (`diseno-mi-trabajo`),
que es la que manda.

- Repositorio: https://github.com/pbakaus/impeccable
- Carpetas copiadas: `.claude/skills/impeccable/` (SKILL.md, `reference/`,
  `scripts/`) y `.claude/agents/impeccable-*.md`, tal como el repo las
  distribuye para Claude Code (opción "Copy from Repository" del README).
- Commit: `0665bd812ae0908fcab17b96fd4f840defb882d9` (2026-10-19)
- Versión de la skill: 4.6.0; motor (`scripts/VERSION`): 0.1.15
- Licencia: Apache 2.0 (copia en `LICENSE`; `NOTICE.md` nombra lo que la
  skill toma de terceros: las referencias de iOS y Android)
- Copiada el 2026-10-19. Leídos enteros antes de instalarla: `SKILL.md`,
  los cuatro subagentes y `reference/craft-floor.md` (el que la skill carga
  antes de cada edición de interfaz); las 42 referencias restantes se
  recorrieron buscando cualquier instrucción que no fuera de diseño: no
  hay. Lo único que toca el sistema es el modo `live` (levanta un servidor
  local en el puerto 8400 y pide ensanchar la CSP del proyecto para
  cargarlo): **no se usa acá** (ver abajo).
- SHA-256 de la copia:
  - `SKILL.md`: `8270bfd275adbfece4c2fb90acdf92b1b0781b37e981ac2bc34d4e0c51eb705b`
  - `scripts/impeccable`: `f5d9fcd37559ed6af782306f71b7688ad1ec5e1a4f8ae1ef4d3168f42523b1b1`
  - `LICENSE`: `02bb8c3b4e70190e3986c0404ad2fd8d639b4f534252d82379cc1b502b6d1812`

## Cómo se usa en este proyecto

Es la caja de herramientas de la revisión de diseño pantalla por pantalla
(desde 2026-10-20): `/impeccable critique <pantalla>` para la lectura de
jerarquía y claridad, `/impeccable audit` para accesibilidad y responsive,
`/impeccable polish` para la pasada final, `/impeccable typeset|layout|
colorize|animate|clarify|distill|quieter` para un eje puntual. Sin argumento
ofrece el menú. Las tres skills de diseño conviven y se ordenan así:

1. **`diseno-mi-trabajo` manda.** Es el sistema de diseño de Colm3na: los
   cuatro colores de marca de cada sindicato, la tipografía fija, el
   encabezado único, la mesa, el título de pantalla, los modales, el
   movimiento. Donde `impeccable` diga otra cosa, gana el proyecto.
   Choques conocidos de su `craft-floor.md`: prohíbe el *kicker* (la
   etiqueta chica arriba de un título) y los números de sección, y acá el
   esquema "Hilo" lleva kicker en acento y el formulario guía del
   constructor numera sus pasos: los dos se quedan. Y sus consejos sobre
   fuentes propias no aplican: la tipografía es la de la skill del proyecto
   (Barlow Condensed + system-ui) y no se cambia por sindicato.
2. **`emil-design-eng`** es la referencia de movimiento (qué animar, con qué
   curva, cuánto tiempo); `impeccable animate` se lee con esa a la par.
3. **`frontend-design`** (Anthropic) queda como dirección visual general.

**Lo que NO se instaló, a propósito:**

- **Los hooks del detector** (`.claude/settings.json` del repo de origen:
  corre el motor tras cada Edit/Write y al terminar el turno). El motor es
  un binario que el lanzador `scripts/impeccable` descarga de GitHub Releases
  en el primer uso (`~/.impeccable/bin/`, con verificación SHA-256). En una
  sesión de Code en la nube ese binario no persiste entre sesiones y
  ejecutar un binario bajado no siempre está permitido, así que no se ata a
  cada edición. La skill prevé esa situación: si el lanzador falla, lee
  `PRODUCT.md` y `DESIGN.md` directo y sigue (sección "Launcher unavailable"
  de `SKILL.md`). Quien quiera el detector en su PC lo prende con
  `/impeccable hooks on` (escribe en `.claude/settings.local.json`, que no
  se versiona).
- **El modo `live`** (servidor local + CSP ensanchada): la CSP de la app es
  una decisión de seguridad (XSK H-0007) y no se abre para una herramienta
  de diseño.
- **`PRODUCT.md` y `DESIGN.md`** todavía no existen: los escribe
  `/impeccable init` (contexto durable del producto, con entrevista) y
  `/impeccable document` (el sistema visual leído del código). Son el
  primer paso de la revisión de diseño, no de la instalación.

## Para actualizarla

Volver a copiar `.claude/skills/impeccable/` y `.claude/agents/impeccable-*`
desde el repositorio (o `npx impeccable update` en una PC), leer el diff
entero, y actualizar commit, versión y SHA-256 de esta ficha en el mismo
commit. La `LICENSE` y el `NOTICE.md` se copian de la raíz del repo de
origen.

## Huella de todos los archivos

`test_skills_terceros.py` compara cada archivo con esta lista (rutas relativas
a esta carpeta; los cuatro subagentes `impeccable-*` viven en `../../agents/`) y falla si aparece uno sin anotar o si alguno cambió. Para
actualizar la skill: volver a copiar, leer el diff y reescribir esta tabla en
el mismo commit.

```
854a2da0f67cbe627908aa450115e83985b7d20cf2cc345adf173f228c6130b8  ../../agents/impeccable-asset-producer.md
6bc62a59f6fef0b749927c8d10e9849ab2411199d86d70772a86f8e83ac309f5  ../../agents/impeccable-documenter.md
c6dadef4ec009dfa9d0717579e327c9cce06463f134add271f6d7f1693621b84  ../../agents/impeccable-finish-reviewer.md
b2d71ff0df7ed49e06dfc4acfce3d3f7eb48afa68be04763ee8c08354df50a07  ../../agents/impeccable-manual-edit-applier.md
02bb8c3b4e70190e3986c0404ad2fd8d639b4f534252d82379cc1b502b6d1812  LICENSE
c60a093c2845fd9fb82f9c6f742ece31f379f8190b535309d32d66c45ccffdcb  NOTICE.md
8270bfd275adbfece4c2fb90acdf92b1b0781b37e981ac2bc34d4e0c51eb705b  SKILL.md
5826bb4bca75d7b891bed17ff03bd3b685dff0e4f26d387fa6190d4ba3f065e4  reference/adapt.md
acbeecbcbf6558d438ed4aec6b85027d72587bf181b8ae12d4dfbe8dce62e9a5  reference/adapt.native.md
058f81f256134841875fd3183e06b37a023de0c877fd2b9eecd97011640791fe  reference/android.md
94b4ce6299fea93d9f256b2d25705961a76bc5ea940c56db4145686ebc99df1b  reference/animate.md
f65689c9848a120c74fbb7be8d9c0c7b4adb6c8580ab014fd59cb84b6c8bd958  reference/audit.md
33a4ac3906140cfd73f65cd35026867e261adf411da0fc6da95770d9b6edeb81  reference/audit.native.md
bd217b7bc011c2346ce94902071ecd940aa017e8f563539e31c1ad38ce256401  reference/bolder.md
6c382f8283756e8a693d832b750f7e4cbff1ca5bdcc3825b2b4ef4da9f21876a  reference/clarify.md
d1fbd55074abb2251bdaa03749d34acc42c38e46e47549f18f5848df57d43c42  reference/colorize.md
6996198844d6459392b816e7bfb7d256f07b6884614e88069ffab5544b4886df  reference/component-review.md
f204158e35616d8d5f0dad8087ee3f1f91c0fe1337fde6e3cf616a51b496822a  reference/craft-floor.md
9205e222bc6565b37fb504ceec93233c2d2a456802b69d16e6b1c44723907c4c  reference/craft.md
7f67463a6417e6df65d4b77a8ac9c79e53324877bca4a96d1fc0985a2a454b7d  reference/critique.md
a83cfd24bf58bc8997540577651a485f1eca38fd324106d8bedeab2394fb169e  reference/degraded/asset-producer.md
bcc05ea92faebb5c74037a9d4263a5ce9a56f5ab07c8ab3c59ee704d8cade745  reference/degraded/documenter.md
c33c4cfa7f0ce0bedde80d4fc3b595e747d0e9b43a77f06cacb8e899802f709d  reference/degraded/finish-reviewer.md
5fae7f8a2fc3ddd49ad0a413446dc44daedef5b6b7de5eb935bd2fbfad646d58  reference/degraded/manual-edit-applier.md
56500b1f9d2fcec8324d7f448d813048b5831a46d3feeb1055bd3eb17ec3660f  reference/delight.md
467956ccf03d24796db860f1e2e4aa54a132f4ff905221f75c7a5cb3f96df02b  reference/distill.md
712a9a1cec93cc4d1bb4a4e9e47dd7c048973eebfa6f428f943386a7bc192f39  reference/doctor.md
a514e830b7f7d962713f50afaf239a10e66292094d9fe6c11a43a245ceb1e42c  reference/document.md
29044a3df6598786b2f9023af89aa6683b9745b7cd9a0c89386da2d0e50e0166  reference/extract.md
b174077972447e829db722dacbf6d6bb643184832b42686f17492348bab9bfe8  reference/generate.md
035c4b02adc17df27b2b42142368052053bf19675b5e1639dab298dc45e4ebca  reference/harden.md
c1d60edf984bb238d3502395a32c1f3e4c2b166ce03eaa8efc2358ada2af6559  reference/hooks.md
fd37f029837277e93f26d69ddb6cc74af2ffe7d71f56df9d9c04adec77ae77d7  reference/init.md
40c87038b5f75147a5952a96237acf312a327bf70c1bcd8e0a5f064625ae9668  reference/ios.md
64802d14087fc96b38ef3881fef8098b36068d07f3b942031637b18eef3dd2af  reference/layout.md
6e7e3b7c4cf331cdb43f4546c164acd6c45a267ce3289dcfa87e13202d98c747  reference/live-setup.md
e21b71b1ea58b851ea77f942054dd110f42bdca68c1a82654a24ce3fda2c635b  reference/live.md
7a52dd7a94ee75f6ae89542c86a1b6e1d306812b16e0d9dbf12d4acad44d148b  reference/mode-operate.md
21e78c8a77badb3f83290cd4577ed3b24bd4dd3b57136d7da75733d4f3ee9ac0  reference/mode-persuade.md
a569989e6a3d6453b4c45e9474e162a15cc54e11732ac6baa7990a6e7cccc0b5  reference/mode-read.md
17647885e0c038ccd0f45be9056fa23f83bb59318d20f15a4ab4ad46ab0467e2  reference/new-work.md
eb713f3d6686bac6431dd874f7b02358b4cf08e879e11bf747d75660dedd685a  reference/onboard.md
a9d2203acd45ca33a13d5c68b02b23ed512425ac15f0e8438318ed124b43729d  reference/operate.md
fb4014a4482231fbbbec71691d94aef854a1ea5380dbd7963074d14a0e579fdb  reference/optimize.md
83c7786c640b0e6ea61e2b2ff0f93193ba1f68e907b32f2bd56f32bb7a60018f  reference/overdrive.md
b8d49a3cab3428d9f351502e9c2c5802cef187e0d2af626ef3e1cd1837fd06bf  reference/polish.md
b0018ae21f320aabfe3ca9d9f8e0c2c5a5bf74c6eb4e572e3d408c38cd19f5ec  reference/quieter.md
4ea8e05d0f88d24f182ad554da84317f90b9730e29fad262143ddf423a1f8645  reference/region-map.md
56285b28b0ffe471761c2ad062d3f933ed2346ca1b617f1323a30fed99a1a852  reference/routing.md
a55f016c046cb6a27c55bd7f346375aeb506a755c4fbca19a5f92dbd42309c23  reference/shape.md
c9943e06ca311258d8aa5a5c65f5beb7a46c57c5e9a2075d2a246bf1337f00bb  reference/typeset.md
edf294a9bb9911edf35bec8f294dd216fe57e1333ccb75f310c621e8aa133e72  reference/visualize.md
e0a25b3b7adde370a854cb1b4866bdc4b565236f0ee65dcdb1b7cd1bc3b6f071  scripts/VERSION
e8720f3aa41135211cc58cc299a39eeda86c75651f4279cc1ede8db10dcc0584  scripts/command-metadata.json
835f19a0a3812f3652dd6979a2ce5597f654fd01f26e1b420b92d5f42b997ce4  scripts/data/font-index-failures.json
47edbdfaf27073c47033d1ac7dfee881be49e2dcbda7671d1157300481dde6da  scripts/data/font-index.json
f5d9fcd37559ed6af782306f71b7688ad1ec5e1a4f8ae1ef4d3168f42523b1b1  scripts/impeccable
e0dcc4cd739c8a6ac9e8ce637c216cf8bd4ddae36a8bac458345bdb5a5d7e252  scripts/impeccable.cmd
4b379aff87ce0f485008a2b6a0dc711d00a869f5cf0ec2459279d6364fbf0c9e  scripts/live-browser-dom.js
c1cb6877ca99a0c1b38ba0c7d59f32702d3022f6821d8045f7133f7c40b6362f  scripts/live-browser-ignores.js
2b45c12bef4e25d40b673044c9f124d1da6dfa72ef3f0c09ff30fdb419048e5d  scripts/live-browser-session.js
0fc9a1c47540fd088a7d917a478bf3341fc477dd3d87489cfc1fdb1009c00b98  scripts/live-browser.js
bb36665889124a0b6e15f16045265737449c3bdcf2712cdb08af3cfa01563e2b  scripts/modern-screenshot.umd.js
```
