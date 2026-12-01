---
id: PER-08
eje: PER
titulo: Mail del dominio: SPF, DKIM y DMARC
tipo: configuracion
herramienta: dig + API de Resend (lectura)
entorno: demo
destructivo: no
owasp: A02:2025
asvs: V6.4.3
cwe: CWE-290
activo: V6, V13, V14
---

## Objetivo

Que el dominio no pueda ser suplantado para mandar mails falsos (códigos de registro, recuperación de clave, avisos a afiliados) y que los reales lleguen. SPF, DKIM y DMARC bien puestos son lo que impide que alguien envíe mail como el sindicato o la plataforma.

## Cómo se corre

1. `dig +short TXT <dominio>` y filtrar `v=spf1`: debe existir un único registro SPF, con los proveedores de envío usados y terminado en `-all` o `~all` según la política elegida; contar las consultas DNS del SPF (límite de diez).
2. `dig +short TXT <selector>._domainkey.<dominio>` para cada selector del proveedor de mail transaccional: la clave pública debe existir. La API del proveedor de mail (Resend) permite leer el estado de verificación del dominio: usar el endpoint que lista los dominios y sus registros.
3. `dig +short TXT _dmarc.<dominio>`: debe existir, con `p=quarantine` o `p=reject`, `rua` apuntando a un buzón que se lee y alineación de SPF y DKIM.
4. Tomar un mail real que el canal ya haya enviado a un buzón del equipo (sin disparar ninguno nuevo desde la app) y revisar sus cabeceras `Authentication-Results`: SPF, DKIM y DMARC en `pass`.
5. Verificar que los subdominios que no mandan mail tienen su propio SPF `v=spf1 -all` y que el remitente configurado en la app (`MAIL_REMITENTE`) pertenece al dominio verificado.

## Resultado esperado

`paso` si SPF, DKIM y DMARC existen, dan `pass` en un mail real y DMARC no está en `p=none` de forma indefinida. La falta de cualquiera de los tres, o un DMARC solo en monitoreo sin plazo, abre hallazgo.

## Notas

El estándar de ASVS tiene un solo punto cercano (recuperación de clave segura, V6.4.3); la protección contra suplantación de mail es buena práctica y no un requisito literal. No prueba la reputación del dominio ni la entrega a casillas corporativas con filtros propios.
