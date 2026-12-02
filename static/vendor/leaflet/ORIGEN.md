# Leaflet vendoreado (mapas de los tableros y las seccionales)

Vendoreado y no por CDN: la CSP no deja cargar nada externo. Se sirve con el
sello `?v=` de `/static/`.

| Paquete | Versión | Licencia | Paquete oficial |
|---|---|---|---|
| leaflet | 1.9.4 | BSD-2-Clause (cabecera de `leaflet.js`) | https://unpkg.com/leaflet@1.9.4/dist/ (npm: `leaflet@1.9.4`) |

Verificado el 2026-12-02: cada archivo es idéntico, byte por byte, al de
`https://unpkg.com/leaflet@1.9.4/dist/`.

SHA-256 de cada archivo (`test_vendoreados.py` los compara; cambiar un archivo
sin actualizar esta lista hace fallar la suite):

```
db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a  leaflet.js
a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6  leaflet.css
066daca850d8ffbef007af00b06eac0015728dee279c51f3cb6c716df7c42edf  images/layers-2x.png
1dbbe9d028e292f36fcba8f8b3a28d5e8932754fc2215b9ac69e4cdecf5107c6  images/layers.png
00179c4c1ee830d3a108412ae0d294f55776cfeb085c60129a39aa6fc4ae2528  images/marker-icon-2x.png
574c3a5cca85f4114085b6841596d62f00d7c892c7b03f28cbfa301deb1dc437  images/marker-icon.png
264f5c640339f042dd729062cfc04c17f8ea0f29882b538e3848ed8f10edb4da  images/marker-shadow.png
```
