# Chart.js vendoreado (gráficos del Panel Sindical y de Encuestas)

El archivo NO está en esta carpeta: vive en `static/chart.umd.min.js` porque lo
referencian las plantillas (`/static/chart.umd.min.js?v=...`). Esta ficha solo
registra su origen y su huella.

| Paquete | Versión | Licencia | Paquete oficial |
|---|---|---|---|
| chart.js | 4.4.9 | MIT | https://cdn.jsdelivr.net/npm/chart.js@4.4.9/dist/chart.umd.min.js (npm: `chart.js@4.4.9`, `dist/chart.umd.js`) |

El archivo es la versión minificada que sirve jsDelivr (dice «Original file:
/npm/chart.js@4.4.9/dist/chart.umd.js» en su cabecera). Verificado el
2026-12-02: idéntico, byte por byte, al que baja esa URL.

SHA-256 (`test_vendoreados.py` lo compara; la ruta es relativa a esta carpeta):

```
bce154080959c574be0bb6b1a924ff32f08ebc6ff460c159171f51c53802c844  ../../chart.umd.min.js
```
