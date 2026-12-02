---
id: ENT-08
eje: ENT
titulo: Las planillas CSV son seguras de entrada y de salida
tipo: dinamico
herramienta: archivos CSV armados a mano + httpx desde Code
entorno: local
destructivo: si
owasp: A05:2025
asvs: V1.2.10
cwe: CWE-1236
activo: V3, V1, V6
---

## Objetivo

Dos riesgos distintos en las planillas. De entrada: un CSV malformado o hostil no
puede romper la carga ni colar datos fuera de lo permitido ni de otro sindicato. De
salida: lo que se exporta y se abre en una planilla de cálculo no puede ejecutar
fórmulas, porque un afiliado puede haber escrito en su nombre o en un campo libre
algo que empieza con `=`, `+`, `-` o `@`, y quien baja el archivo es un operador.

## Cómo se corre

1. Inventariar todas las puertas de carga de planillas y todas las exportaciones CSV.
2. Entrada, para cada puerta, mandar: codificaciones distintas (UTF-8 con y sin BOM,
   Latin-1), separadores mezclados, comillas sin cerrar, campos con saltos de línea,
   una fila con más columnas y otra con menos, un campo enorme, miles de filas por
   encima del tope, una cabecera repetida, caracteres de control, y un identificador
   de otro sindicato dentro de la planilla.
3. Verificar que el ensayo previo y la carga usan el mismo análisis, que el exceso
   de filas o de bytes se rechaza entero y que una fila inválida no deja la carga a
   medias.
4. Salida: cargar por la app, en cada campo libre que luego se exporte, valores que empiezan
   con cada uno de los caracteres de fórmula (`=`, `+`, `-`, `@`, tabulación y retorno de
   carro), con una fórmula inofensiva de aritmética y con una que invoca una función de la
   planilla. Bajar cada CSV.
5. Comprobar que esos valores salen neutralizados (prefijados con una comilla simple
   o equivalente) y escapados según las reglas de comillas del formato, sin
   alterar los números legítimos, y que el nombre de archivo de la descarga no se
   arma con datos del usuario sin sanear.
6. Abrir el archivo exportado en una planilla de cálculo y verificar que ninguna
   celda se evalúa como fórmula.

## Resultado esperado

`paso` si la carga rechaza o acota todo caso hostil y toda exportación neutraliza
las celdas peligrosas. Una celda evaluada, una carga a medias o un dato de otro
sindicato aceptado abre hallazgo.

## Notas

Escribe en la base local. No prueba el contenido del PDF ni de la planilla de
cálculo nativa, ni qué hace cada programa que abra el archivo, solo que el archivo
no lleve lo que se ejecutaría.
