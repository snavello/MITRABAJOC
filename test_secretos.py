"""Cifrado de secretos en reposo (secretos.py, PLAN_EVENTOS.md E11): la clave
vive fuera de la base, sin clave no se guarda nada y un valor ilegible nunca
levanta una excepción hacia afuera.

Correr con: python -m pytest test_secretos.py -q
"""
import pytest

import secretos


@pytest.fixture(autouse=True)
def _sin_clave(monkeypatch):
    monkeypatch.delenv("SECRETOS_CLAVE", raising=False)


def test_sin_clave_no_se_puede_cifrar():
    assert not secretos.disponible()
    with pytest.raises(secretos.ErrorSecretos):
        secretos.cifrar("APP_USR-123")


def test_clave_invalida_no_cuenta_como_disponible(monkeypatch):
    monkeypatch.setenv("SECRETOS_CLAVE", "esto-no-es-una-clave-fernet")
    assert not secretos.disponible()
    with pytest.raises(secretos.ErrorSecretos):
        secretos.cifrar("x")


def test_ida_y_vuelta(monkeypatch):
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    assert secretos.disponible()
    cifrado = secretos.cifrar("APP_USR-1234567890")
    assert cifrado and "APP_USR" not in cifrado               # no queda en claro
    assert secretos.descifrar(cifrado) == "APP_USR-1234567890"
    assert secretos.cifrar("APP_USR-1234567890") != cifrado    # cada cifrado es distinto


def test_descifrar_nunca_lanza(monkeypatch):
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    cifrado = secretos.cifrar("valor")
    assert secretos.descifrar("") == ""
    assert secretos.descifrar("basura") == ""
    assert secretos.descifrar(cifrado[:-3]) == ""              # alterado
    # Con otra clave (rotada o equivocada) el valor queda ilegible, no explota.
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    assert secretos.descifrar(cifrado) == ""
    # Y sin clave, tampoco.
    monkeypatch.delenv("SECRETOS_CLAVE")
    assert secretos.descifrar(cifrado) == ""


def test_la_clave_se_lee_en_cada_llamada(monkeypatch):
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    cifrado = secretos.cifrar("a")
    monkeypatch.delenv("SECRETOS_CLAVE")
    assert secretos.descifrar(cifrado) == ""
    assert not secretos.disponible()
