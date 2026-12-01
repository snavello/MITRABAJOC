---
id: IDS-10
eje: IDS
titulo: Plataforma y los Super Admin deben ingresar con un segundo factor
tipo: revision
herramienta: lectura dirigida (Code) + prueba manual con SDN
entorno: codigo
destructivo: no
owasp: A07:2025
asvs: V6.3.3
cwe: CWE-308
activo: V6, V8, V14
---

## Objetivo

Que las cuentas que pueden dar de alta sindicatos, restablecer claves o ver
datos de todo un padrón (usuarios de plataforma y Super Admin de cada
sindicato) no dependan de una sola clave. Este test dice cuándo el segundo
factor está cumplido y qué se mira.

## Cómo se corre

1. Revisar si existe el enrolamiento de un segundo factor y dónde se guarda
   el secreto (cifrado, nunca en claro ni en un log), y si el código se
   valida con una ventana corta y de un solo uso.
2. Revisar la recuperación: perder el factor tiene que exigir una prueba de
   identidad equivalente a la del alta, y un reseteo de clave no puede
   saltear el factor.
3. Revisar el ingreso por identidad alternativa (Google): si una cuenta con
   segundo factor puede entrar sin él por ese camino, el factor no protege.
4. Recorrer las rutas de login de plataforma y de panel y confirmar que la
   sesión solo se abre después del segundo paso; revisar el freno de intentos
   del código.
5. Pedir a quien administra la lista de cuentas que deben tenerlo y comprobar el
   enrolamiento de cada una, sin ver secretos.

## Resultado esperado

`paso` si toda cuenta de plataforma y todo Super Admin tienen segundo factor
obligatorio, sin camino que lo saltee. Una cuenta sin segundo factor
abre un hallazgo con dueño a asignar; con datos reales, bloquea producción.

## Notas

No prueba llaves físicas ni passkeys: si se eligen, se agrega un caso. Un
correo no cuenta como factor (ASVS 6.3.6).
