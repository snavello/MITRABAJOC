# XSANDERS Security Kit (XSK) — El método

Este archivo es **genérico**: no menciona ningún sistema en particular. Es lo
que se extrae cuando XSK pasa a repositorio propio. Lo específico de cada
sistema evaluado vive en `proyectos/<nombre>/`.

**Sobre el nombre.** El kit se llama XSANDERS Security Kit. «XSSK» se usa solo
hacia adelante, para lo nuevo; nada de lo existente se renombra: la carpeta
`xsk/`, la skill `xsk` y los ids `H-0000` quedan como están.

XSK es un método para llevar un sistema a un estado de seguridad
**verificado** antes de exponerlo a usuarios reales, y para mantenerlo ahí. Se
ejecuta con un agente de código (Claude Code) como brazo: revisa el código,
corre análisis estático, ataca el entorno de prueba, configura el perímetro y
lleva el registro. La persona decide alcance, acepta riesgos y aprueba
correcciones.

## Principios

1. **Todo test se conecta a un activo.** Se testea lo que el modelo de
   amenazas dice que está en juego, no lo que una lista genérica trae. Un
   test que no protege ningún activo del sistema no entra al alcance.
2. **Hechos, no derivados.** El registro guarda probabilidad, daño y
   complejidad; el riesgo y el ranking se calculan al mostrarlos. Cambiar la
   escala no reescribe la historia.
3. **Nada se borra.** Un hallazgo cambia de estado; nunca desaparece. Un
   riesgo aceptado se acepta con motivo y firma.
4. **Cada corrección deja un test.** Si no hay test de regresión, la
   corrección no está cerrada.
5. **Lo que no se puede probar no se afirma.** Resistir un DDoS real no se
   prueba desde una máquina: se delega al perímetro y se verifica que el
   perímetro esté configurado. El informe dice eso, no "resiste DDoS".
6. **El kit no es un arma cargada.** Credenciales y tokens en variables de
   entorno, nunca en el registro. Los hallazgos abiertos se tratan como
   confidenciales (ver "Confidencialidad del registro").
7. **Estándares desde el día uno.** Cada test y cada hallazgo referencian
   OWASP Top 10 (2025), ASVS 5.0 y CWE; los del eje de IA suman el Top 10 de
   aplicaciones con LLM y, si tratan de agentes, el de aplicaciones con
   agentes. Cuando un estándar cambia de edición, la referencia anterior se
   conserva en una clave aparte: nada se borra. Agregarlo después es el
   trabajo que nadie hace.

## Las once etapas

### Etapa 0 — Configuración
Qué necesita el método para correr sobre este sistema: URLs de los entornos
de prueba, cuentas de cada rol para atacar, acceso a la infraestructura
(API del hosting, DNS, perímetro), acceso al repositorio y a la
observabilidad. Sale `configuracion.md` con **qué se necesita, qué se tiene,
qué falta y dónde vive cada cosa** (los valores sensibles, en `.env`; el
archivo solo nombra la variable). Declara también en qué entornos se puede
pegar y en cuáles se puede romper (ver "Entornos"), y desde qué fecha rigen
los plazos de corrección (`plazos_desde`).

### Etapa 1 — Relevamiento
Qué es el sistema, para quién, qué datos maneja, quién lo opera, qué
regulación lo alcanza. Se hace **preguntando a la persona, de a una**, y
leyendo la documentación del proyecto. Sale `relevamiento.md` con la lista
de **activos** (qué vale la pena robar, alterar o tirar abajo) y de
**actores** (roles legítimos y atacantes plausibles).

### Etapa 2 — Mapeo y modelo de amenazas
La superficie técnica **generada desde el código**, no de memoria: rutas y
métodos, qué autenticación exige cada una, cookies, archivos que se suben y
cómo se sirven, llamadas a servicios externos, secretos que el sistema lee,
dependencias, dónde corre. Sale `mapa.md`. Sobre eso, el modelo de amenazas
(STRIDE por componente o por activo): para cada activo, quién lo querría,
por dónde entraría y qué pasaría. Sale `amenazas.md`.

### Etapa 3 — Alcance
Qué ejes entran en **esta iteración** y por qué (lo que bloquea salir a
producción primero). El alcance es por ejes, no por tests sueltos. Sale
`alcance.md` con la iteración numerada.

### Etapa 4 — Herramientas
Para cada test del catálogo, con qué se corre: skill de revisión de código,
análisis estático (dependencias, secretos, patrones), test dinámico contra el
entorno, verificación de configuración por API, o revisión manual. Se anota
en el propio test del catálogo. Las herramientas se instalan y se prueban
antes de empezar la batería.

### Etapa 5 — Ejecución
La batería se corre **por eje y en pasos**. Cada corrida deja un archivo en
`corridas/` con fecha, eje, entorno, y por test: pasó / falló / no aplica /
error, con la evidencia. Un test que falla abre un hallazgo (o reabre uno).

### Etapa 6 — Registro
Un archivo por hallazgo (`hallazgos/H-NNNN.md`): qué se encontró, cómo se
reproduce, qué activo compromete, qué estándar lo describe, qué se sugiere.
Numeración correlativa, nunca se reutiliza un número.

### Etapa 7 — Clasificación
Ver "Escala de riesgo". Se clasifica **cada hallazgo, por separado, con la
persona**: la probabilidad y el daño son un juicio sobre este sistema, no un
número que sale de una tabla.

### Etapa 8 — Corrección
Por orden del ranking y dentro de su plazo (ver "Escala de riesgo"). Una rama
por hallazgo (`fix/xsk-H-NNNN`), con su test de regresión en la suite del
proyecto. El hallazgo pasa a `corregido` al mergear y a `verificado` cuando
la re-ejecución del test original pasa. Lo que no se corrige se **acepta**
explícitamente (motivo, quién, hasta cuándo) o queda `abierto` con dueño. No
hay prórroga: lo vencido se corrige o se acepta con fecha.

### Etapa 9 — Registro continuo
Una página del sistema evaluado muestra: etapa actual, avance por eje,
ranking de expuestos no corregidos con su plazo, historial de corridas, la
antigüedad de la última corrida de cada eje y del mapa, los criterios de
salida y **cómo seguir**. Todo sale de los archivos de `proyectos/<nombre>/`.
Al cerrar cada iteración se propone la siguiente.

### Etapa 10 — Vigilancia
La seguridad que se verificó un día se gasta sola. La vigilancia es lo que la
mantiene después de la última iteración, con tres relojes:

- **El mundo cambia.** Aparecen avisos sobre piezas que no se tocaron. Una
  auditoría de dependencias corre todos los días sobre la rama que despliega,
  además de en cada integración, y avisa a quien corresponde. Frena la
  integración, tiene una lista de excepciones explícita (cada una con motivo y
  vencimiento) y la herramienta que audita está fijada a una versión.
- **El sistema cambia.** El mapa de la superficie no puede quedar viejo: se
  regenera cuando cambian rutas, terceros o secretos, y como mucho a los 30
  días. Y toda funcionalidad nueva pasa por el kit: **todo plan de trabajo
  lleva una sección corta de seguridad** con las rutas nuevas y el guardián de
  cada una, los datos que toca, los terceros que suma, los secretos que lee y
  el activo del modelo de amenazas que afecta.
- **El tiempo pasa.** Lo `verificado` se re-corre en cada promoción a
  producción o a la demo y, como mucho, cada 30 días. Un eje cuya última
  corrida es más vieja que eso deja de contar como probado.

## Escala de riesgo

Simplificación del OWASP Risk Rating. Dos juicios de 1 a 5:

| Valor | Probabilidad (que ocurra) | Daño (si ocurre) |
|---|---|---|
| 1 | Requiere acceso privilegiado y conocimiento interno | Molestia, sin datos ni servicio afectados |
| 2 | Requiere condiciones poco comunes | Un usuario afectado, reversible |
| 3 | Un atacante motivado con herramientas comunes lo logra | Varios usuarios o un cliente afectados, reversible |
| 4 | Se puede automatizar; hay herramientas públicas | Datos sensibles expuestos o servicio caído; daño reputacional |
| 5 | Ocurre solo, o cualquiera lo hace sin esfuerzo | Datos sensibles masivos, daño legal, pérdida de clientes |

**Riesgo = probabilidad × daño** (1 a 25):

| Riesgo | Nivel | Regla |
|---|---|---|
| 15–25 | **Crítico** | Bloquea producción. Se corrige antes que cualquier otra cosa. |
| 10–14 | **Alto** | Bloquea producción. |
| 5–9 | **Medio** | Puede salir con dueño y fecha asignados. |
| 1–4 | **Bajo** | Se registra; se corrige cuando conviene o se acepta. |

**Complejidad de corrección** (1 = un cambio de configuración; 5 = rediseño)
es el segundo criterio del ranking: a igual riesgo, primero lo más fácil.

**Plazos de corrección** (decisión sobre el nivel, no sobre el hallazgo):

| Nivel | Plazo |
|---|---|
| Crítico | 7 días |
| Alto | 30 días |
| Medio | 90 días |
| Bajo | sin plazo |

El plazo cuenta desde que se encontró el hallazgo o desde que la regla rige
en el proyecto (`plazos_desde` de `configuracion.md`), lo que sea más tarde.
Solo corre para los no cerrados. Un plazo vencido bloquea la salida (ver el
criterio). No hay prórroga: se corrige o se acepta con fecha.

**Explotación activa.** Un hallazgo puede llevar `explotacion_activa: si`
cuando hay explotación conocida en el mundo. Sube la urgencia, no el riesgo:
va primero en el ranking, pero su riesgo y su nivel no cambian.

**Ranking** = hallazgos no cerrados (`abierto`, `en_correccion`): primero los
de explotación activa, después por riesgo descendente y complejidad
ascendente.

## Estados de un hallazgo

`abierto` → `en_correccion` → `corregido` → `verificado`, o `abierto` →
`aceptado`. Un `verificado` que vuelve a fallar en una corrida vuelve a
`abierto` (y el archivo lo anota: la historia importa).

## Entornos

Cada test del catálogo declara dónde corre:

- `codigo`: se lee el repositorio, no hay nada que atacar.
- `local`: la aplicación y su base levantadas en la máquina de quien evalúa,
  con datos de demostración. Acá se puede romper.
- `descartable`: un servicio de infraestructura real creado para la corrida y
  borrado al terminar. Acá se puede romper y se mide lo que solo existe en la
  infraestructura real (carga, red).
- Los entornos con datos de personas o de trabajo real (por ejemplo, pruebas y
  demostración) son **de solo lectura**: pedidos que no escriben y consultas a
  las API de configuración de los proveedores.

**Nada destructivo corre en un entorno con datos reales.** Un test con
`destructivo: si` no puede declarar un entorno de solo lectura; el motor lo
rechaza. Lo que rompe datos (fuerza bruta, escrituras cruzadas entre cuentas)
corre en `local` o en `descartable`.

## Confidencialidad del registro

Si el repositorio del sistema evaluado es **público**, los hallazgos abiertos
(con sus pasos para reproducirlos) no se escriben en él: viven en un registro
**privado** aparte, y en el público queda una ficha mínima por hallazgo (id,
eje, nivel, estado, fechas). Un hallazgo pasa al registro público completo
recién cuando está `verificado`. Y un test del catálogo dice **qué se
verifica y cómo**, nunca qué está mal hoy en el sistema.

## Registro público y registro privado

Un proyecto cuyo repositorio es público declara en `configuracion.md`
`registro_privado: si` y `reservado_desde: AAAA-MM-DD`. Desde entonces el
detalle de todo hallazgo sin verificar vive en el registro privado, y en el
público queda una **ficha reservada** (`reservado: si`).

- **Lleva**: id, eje, estado, probabilidad, daño, complejidad y fecha de
  hallazgo. Si hay explotación conocida, `explotacion_activa`. Si está
  aceptado, quién y hasta cuándo.
- **No lleva**: título, test, referencias, aclaración, motivo ni cuerpo. El
  motor rechaza cualquier otra clave y cualquier texto debajo de la cabecera.
- **Cuenta igual**: su riesgo, su nivel, su plazo, su lugar en el ranking y si
  bloquea la salida salen de esos mismos campos. En la página se ve como
  «Hallazgo reservado» y el nombre del eje.
- **Lo que el motor exige**: un hallazgo abierto, o encontrado desde
  `reservado_desde` y sin verificar, que no sea ficha reservada hace fallar la
  lectura del registro.
- **Cuándo vuelve el detalle**: al quedar `verificado`. Ahí la ficha deja de
  ser reservada y el archivo pasa a la plantilla común, con todo su cuerpo.
- **Las corridas**: no se publican las que traen resultados que fallan. En el
  público solo queda lo que no revela qué falla hoy.

Sin `registro_privado`, nada de esto rige: el kit sirve igual a un proyecto
que guarda todo en un repositorio privado.

## Criterio de salida a producción

Son siete criterios. Cada uno está en `cumple`, `no_cumple` o `sin_dato` (los
que dependen de la fecha no se pueden calcular si no se sabe qué día es).
Se sale cuando **todos** cumplen:

1. **Ningún Crítico ni Alto sin cerrar**: ningún hallazgo Crítico ni Alto en
   `abierto` o `en_correccion`.
2. **Plazos al día**: ningún hallazgo con el plazo de corrección vencido.
3. **Aceptaciones vigentes**: todo `aceptado` tiene una fecha firme
   (`AAAA-MM-DD`) y no está vencida. Una aceptación sin fecha firme no vence
   nunca, así que no cuenta como vigente (todo aceptado lleva motivo, quién y
   hasta cuándo).
4. **Sin tests en error**: ningún test cuyo último resultado sea `error` (un
   test que no pudo correr no es un test que pasó).
5. **Tests de salida en paso**: todo test marcado `salida: si` en el catálogo
   tiene `paso` como último resultado; si el catálogo no marca ninguno, el
   criterio no se cumple (un requisito vacío no autoriza a salir). Son los que verifican el origen cerrado
   detrás del perímetro, la vigilancia de dependencias andando y el
   perímetro y la observabilidad en el **mismo entorno** que sale a
   producción, no en uno parecido.
6. **Corridas vigentes**: todo eje con tests en el catálogo tiene una corrida
   de 30 días o menos.
7. **Mapa vigente**: el mapa de la superficie se generó hace 30 días o menos.

## Formato de los archivos

Todo es Markdown con una cabecera de líneas `clave: valor` entre `---`
(sin YAML real: no hace falta una dependencia para leer esto). Las claves de
cada tipo de archivo están en la plantilla correspondiente:
`catalogo/_plantilla.md`, `proyectos/<nombre>/hallazgos/_plantilla.md`,
`proyectos/<nombre>/corridas/_plantilla.md`. El motor (`motor/`) las lee y
falla nombrando la clave que falta.
