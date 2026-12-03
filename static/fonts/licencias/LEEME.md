# Tipografías vendoreadas

Todas con licencia SIL Open Font License 1.1 (texto en este directorio). Se sirven
desde /static/fonts (la CSP no deja cargar fuentes de terceros). Subconjunto latino
(U+0000-00FF y signos comunes), suficiente para el castellano.

| Archivo | Familia | Ejes | Origen | Uso |
|---|---|---|---|---|
| barlow-condensed-bold.woff2 | Barlow Condensed | 700 | Google Fonts | títulos de toda la app |
| manrope.woff2 | Manrope | peso 300–800 (variable) | Google Fonts, 2026-10-23 | modelo Laguna (PLAN_TEMAS.md) |
| anton.woff2 | Anton | 400 | Google Fonts, 2026-10-23 | titulares del modelo Noticiero |
| archivo.woff2 | Archivo | peso 100–900, ancho 62–125% (variable) | Google Fonts, 2026-10-23 | texto del modelo Noticiero |
| cinzel-700.woff2 | Cinzel | 700 | Google Fonts, 2026-11-12 | títulos de la Fiesta (`static/fiesta/fiesta.css`) |
| playfair-italic.woff2 | Playfair Display | itálica 400–900 (variable) | Google Fonts, 2026-11-12 | detalles en cursiva de la Fiesta |

## Modelos de ticket de Eventos (2026-12-03)

Las que usan las hojas de `static/fiesta/tickets/*.css` (PLAN_EVENTOS.md, E21). Bajadas del registro de
npm (paquetes de Fontsource, todos SIL OFL 1.1), solo el subconjunto `latin`. Cada hoja declara sus
`@font-face`, así solo baja la tipografía del modelo que se usa. La licencia de cada familia es el
`OFL-*.txt` de este directorio.

| Archivo | Familia | Ejes | Paquete npm | SHA-256 |
|---|---|---|---|---|
| hanken-grotesk.woff2 | Hanken Grotesk | peso 100–900 (variable) | @fontsource-variable/hanken-grotesk 5.3.0 | e9201eddf1d41d0b62253295d869ce3cf65768f7102b797f02c7f8c876b4a9d5 |
| jetbrains-mono.woff2 | JetBrains Mono | peso 100–800 (variable) | @fontsource-variable/jetbrains-mono 5.3.0 | 18be452724bfdc236c074ca94a249a7f41a86752c7d04ab258ce9ed5651f6a7e |
| bricolage-grotesque.woff2 | Bricolage Grotesque | peso 200–800 (variable) | @fontsource-variable/bricolage-grotesque 5.3.0 | a97804dc9fbe5fc972a08018c5eda4dab7ef2346f64c57e61419d05e6de4ea1c |
| source-serif-4-italic.woff2 | Source Serif 4 | itálica, peso 200–900 (variable) | @fontsource-variable/source-serif-4 5.3.1 | b4f56ddc9873487f1c9a3ad5bbce31982fe89b951f57e4604f62b4c8a540fb19 |
| big-shoulders-display.woff2 | Big Shoulders Display | peso 100–900 (variable) | @fontsource-variable/big-shoulders-display 5.3.0 | 075292b13a638821b34726b33e49b3b711c4b9bee9b42f2bb68fa3b6ec888f2b |
| archivo-italic.woff2 | Archivo | itálica, peso 100–900, ancho 62–125% (variable) | @fontsource-variable/archivo 5.3.0 (`wdth-italic`) | d63de74ee5ad92cd506c8dd0f795e84bd084aea8eef90173b5d2464096c5fa4a |
| barlow-400.woff2 | Barlow | 400 | @fontsource/barlow 5.3.0 | b0a8ad37ac45f5fb22ced461576db72e44e295107aad7a9c8a7a4bad728fd03b |
| barlow-600.woff2 | Barlow | 600 | @fontsource/barlow 5.3.0 | 4b52ddd4836b592df0e4832b8286956883cdc651b015126bdd18f184b7f90cc3 |
| barlow-condensed-600.woff2 | Barlow Condensed | 600 | @fontsource/barlow-condensed 5.3.0 | 215a93c696f442034a46fbb382958f753fda60e30490683aeea6b235fcbb2b66 |
| barlow-condensed-800.woff2 | Barlow Condensed | 800 | @fontsource/barlow-condensed 5.3.0 | 2515494e8cc2ca07c86ea78766cfa104b796aa6ed5d66821c01d51dbb0b52bce |
| libre-caslon-text-400.woff2 | Libre Caslon Text | 400 | @fontsource/libre-caslon-text 5.3.0 | 29310efc1007f608549e29ff78fa5ce8dffe0c1aa82c21b082d1de9dfc7334f0 |
| libre-caslon-text-italic.woff2 | Libre Caslon Text | itálica 400 | @fontsource/libre-caslon-text 5.3.0 | 20eac03c053229ce982a337fce41f12e42e18d33c4e29d8e89188ef4fa970425 |

Licencias: `OFL-hanken-grotesk.txt`, `OFL-jetbrains-mono.txt`, `OFL-bricolage-grotesque.txt`,
`OFL-source-serif-4.txt`, `OFL-big-shoulders-display.txt`, `OFL-barlow.txt`, `OFL-barlow-condensed.txt`,
`OFL-libre-caslon-text.txt` (la de Archivo ya estaba: `OFL-archivo.txt`).

Notas: Barlow Condensed 700 ya estaba (`barlow-condensed-bold.woff2`). La itálica de Archivo con ancho
variable pesa ~100 KB: solo la baja el modelo Impulso. No se sumó el subconjunto `latin-ext`.
