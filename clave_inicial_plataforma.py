# -*- coding: utf-8 -*-
"""Primera clave de un usuario de plataforma, desde la consola del servidor.

Los usuarios iniciales de plataforma nacen sin clave utilizable. Lo normal es
que otro superadmin le restablezca la clave desde /plataforma/usuarios; esta
herramienta es para el arranque, cuando ningún superadmin puede entrar.

    python clave_inicial_plataforma.py USUARIO
        Ensayo: dice qué haría. No escribe nada.

    python clave_inicial_plataforma.py USUARIO --si --quien NOMBRE
        Genera una clave transitoria al azar, la guarda hasheada, obliga a
        cambiarla en el primer ingreso (vence a los 7 días, igual que el
        restablecimiento del panel) y deja el hecho en la bitácora de
        plataforma (sin la clave). La clave se muestra UNA sola vez.

Solo actúa sobre un usuario de plataforma existente y activo. Corre en la
Shell o en un Job de Render, o en local.
"""
import argparse
import secrets
import string
import sys

import auth
import db

LARGO_CLAVE = 20
_ALFABETO = string.ascii_letters + string.digits


def generar_clave() -> str:
    return "".join(secrets.choice(_ALFABETO) for _ in range(LARGO_CLAVE))


def aplicar(usuario: str, quien: str, confirmar: bool):
    """Devuelve (clave_o_None, mensaje). Lanza ValueError si no corresponde."""
    fila = db.usuario_plataforma_por_usuario(usuario)
    if not fila:
        raise ValueError(f"No existe el usuario de plataforma «{usuario}».")
    if not fila.activo:
        raise ValueError(f"El usuario «{fila.usuario}» está inactivo.")
    if not confirmar:
        aviso = (" ATENCIÓN: ya tiene una clave y la reemplazaría." if fila.clave_hash else "")
        return None, (f"Ensayo: le generaría una clave transitoria al azar a "
                      f"«{fila.usuario}» (vence a los 7 días, obliga a cambiarla)."
                      f"{aviso} No se escribió nada. Para aplicarlo: --si --quien NOMBRE.")
    quien = " ".join((quien or "").split())          # una línea, sin saltos ni espacios de más
    if not quien:
        raise ValueError("Con --si hace falta --quien NOMBRE (queda en la bitácora).")
    clave = generar_clave()
    db.resetear_clave_plataforma(fila.id, auth.hashear_clave(clave))
    db.registrar_log_plataforma("reseteo", "consola", objetivo=fila.usuario,
                                detalle=f"clave inicial por consola, a pedido de {quien}")
    return clave, f"Listo. Clave transitoria de «{fila.usuario}» (se muestra una sola vez):"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("usuario")
    ap.add_argument("--si", action="store_true", help="aplicar (sin esto es un ensayo)")
    ap.add_argument("--quien", default="", help="quién lo pide (obligatorio con --si)")
    a = ap.parse_args(argv)
    try:
        clave, msg = aplicar(a.usuario, a.quien, a.si)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(msg)
    if clave:
        print(clave)
    return 0


if __name__ == "__main__":
    sys.exit(main())
