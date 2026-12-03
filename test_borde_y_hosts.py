"""IP del visitante y nombres de host aceptados (entorno.py y main.py)."""
import pytest
from starlette.requests import Request

import entorno
import main


def _pedido(cabeceras, cliente=("10.0.0.9", 1234)):
    return Request({"type": "http", "headers": [(k.lower().encode(), v.encode()) for k, v in cabeceras.items()],
                    "client": cliente, "method": "GET", "path": "/", "query_string": b""})


def test_ip_prefiere_la_cabecera_del_borde():
    r = _pedido({"CF-Connecting-IP": "203.0.113.5", "X-Forwarded-For": "198.51.100.1, 10.0.0.1"})
    assert main._ip_de(r) == "203.0.113.5"


def test_ip_sin_cabecera_del_borde_sigue_como_antes():
    assert main._ip_de(_pedido({"X-Forwarded-For": "198.51.100.1, 10.0.0.1"})) == "198.51.100.1"
    assert main._ip_de(_pedido({})) == "10.0.0.9"


def test_ip_cabecera_del_borde_vacia_se_ignora():
    assert main._ip_de(_pedido({"CF-Connecting-IP": "  ", "X-Forwarded-For": "198.51.100.1"})) == "198.51.100.1"


def test_hosts_permitidos_incluye_los_del_entorno(monkeypatch):
    monkeypatch.delenv("HOSTS_PERMITIDOS", raising=False)
    monkeypatch.delenv("URL_PUBLICA", raising=False)
    h = entorno.hosts_permitidos()
    assert {"mitrabajo-pruebas.onrender.com", "mitrabajo.onrender.com", "pruebas.micolmena.com.ar", "demo.micolmena.com.ar"} <= h


def test_url_publica_por_defecto_es_la_del_dominio_propio(monkeypatch):
    monkeypatch.delenv("URL_PUBLICA", raising=False)
    monkeypatch.setattr(entorno, "ENTORNO", "pruebas")
    assert entorno.url_publica() == "https://pruebas.micolmena.com.ar"
    monkeypatch.setattr(entorno, "ENTORNO", "demo")
    assert entorno.url_publica() == "https://demo.micolmena.com.ar"


def test_hosts_permitidos_suma_la_variable(monkeypatch):
    monkeypatch.setenv("HOSTS_PERMITIDOS", "demo.ejemplo.org, OTRO.ejemplo.org")
    monkeypatch.setenv("URL_PUBLICA", "https://app.ejemplo.org/")
    h = entorno.hosts_permitidos()
    assert {"demo.ejemplo.org", "otro.ejemplo.org", "app.ejemplo.org"} <= h


@pytest.mark.parametrize("env,host,esperado", [
    ("local", "ejemplo.invalid", True),
    ("pruebas", "pruebas.micolmena.com.ar", True),
    ("pruebas", "Pruebas.MiColmena.com.ar:443", True),
    ("pruebas", "ejemplo.invalid", False),
    ("pruebas", None, False),
    ("demo", "mitrabajo.onrender.com", True),
    ("demo", "ejemplo.invalid", False),
])
def test_host_permitido(monkeypatch, env, host, esperado):
    monkeypatch.setattr(entorno, "ENTORNO", env)
    monkeypatch.delenv("HOSTS_PERMITIDOS", raising=False)
    monkeypatch.delenv("URL_PUBLICA", raising=False)
    assert entorno.host_permitido(host) is esperado


def test_middleware_rechaza_host_ajeno_y_deja_pasar_la_sonda(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(entorno, "ENTORNO", "pruebas")
    c = TestClient(main.app, raise_server_exceptions=False)
    assert c.get("/ingresar", headers={"host": "ejemplo.invalid"}).status_code == 400
    assert c.get("/healthz", headers={"host": "10.1.2.3:10000"}).status_code == 200
    assert c.get("/healthz", headers={"host": "ejemplo.invalid"}).status_code == 200
    assert c.get("/ingresar", headers={"host": "pruebas.micolmena.com.ar"}).status_code == 200


def test_base_url_usa_la_configurada(monkeypatch):
    monkeypatch.setenv("URL_PUBLICA", "https://app.ejemplo.org/")
    assert main._base_url(_pedido({"host": "otro.invalid"})) == "https://app.ejemplo.org"
    monkeypatch.delenv("URL_PUBLICA")
    assert main._base_url(_pedido({"host": "otro.invalid"})).endswith("otro.invalid")


def test_url_publica_por_defecto_y_configurada(monkeypatch):
    monkeypatch.delenv("URL_PUBLICA", raising=False)
    monkeypatch.setattr(entorno, "ENTORNO", "pruebas")
    assert entorno.url_publica() == entorno.URLS["pruebas"]
    monkeypatch.setenv("URL_PUBLICA", "https://app.ejemplo.org/")
    assert entorno.url_publica() == "https://app.ejemplo.org"
    monkeypatch.setattr(entorno, "ENTORNO", "local")
    monkeypatch.delenv("URL_PUBLICA")
    assert entorno.url_publica() == ""
