---
id: H-0000
titulo: Una frase que diga qué está mal, no qué habría que hacer
eje: IDS
test: IDS-00
estado: abierto
probabilidad: 3
dano: 3
complejidad: 2
owasp: A07:2025
asvs: V6.3.1
cwe: CWE-307
encontrado: 2026-01-01
corrida: 2026-01-01-0000-IDS
# owasp es el Top 10:2025 y asvs un requisito de ASVS 5.0 (ver xsk/motor/estandares.py).
# Opcionales según el estado:
# explotacion_activa: si|no  (hay explotación conocida en el mundo: sube la urgencia, no el riesgo)
# Plazo de corrección: Crítico 7 días, Alto 30, Medio 90, Bajo sin plazo (desde `encontrado` o desde `plazos_desde` de configuracion.md, lo más tardío)
# dueno: quien lo corrige
# fecha_limite: AAAA-MM-DD (obligatoria en los Medios que salen a producción)
# rama: fix/xsk-H-0000
# corregido_en: hash del commit
# verificado_en: AAAA-MM-DD-HHMM-EJE (la corrida que lo confirmó)
# aceptado_por / aceptado_hasta / motivo: obligatorias si estado es aceptado
---

## Qué se encontró

Descripción precisa. Qué activo compromete y cómo.

## Cómo se reproduce

Pasos exactos, con el entorno y la cuenta usada. Si hay un script, cuál.

## Evidencia

Lo que se vio: respuesta, captura, línea de código (`archivo.py:123`).

## Qué se sugiere

La corrección propuesta y, si hay más de una, por qué esta.

## Historia

- AAAA-MM-DD: abierto en la corrida X.
- (cada cambio de estado, una línea; nunca se borra una)
