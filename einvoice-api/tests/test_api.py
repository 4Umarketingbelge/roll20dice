from conftest import base
from fastapi.testclient import TestClient

from einvoice.api import app

client = TestClient(app)


def test_formats_and_health():
    assert {f["key"] for f in client.get("/v1/formats").json()} >= {"peppol-bis-3", "factur-x"}
    assert client.get("/health").json()["status"] == "ok"


def test_convert_json_and_xml():
    r = client.post("/v1/convert?format=peppol-bis-3&official=false", json=base())
    assert r.status_code == 200 and r.json()["xml"].startswith("<?xml")
    r = client.post("/v1/convert?format=factur-x&official=false", json=base(), headers={"Accept": "application/xml"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert b"CrossIndustryInvoice" in r.content


def test_convert_invalid_returns_422():
    r = client.post("/v1/convert", json={"number": "x"})
    assert r.status_code == 422 and r.json()["valid"] is False


def test_check_endpoint():
    xml = client.post("/v1/convert?format=peppol-bis-3&official=false", json=base()).json()["xml"]
    r = client.post("/v1/check?official=false", content=xml, headers={"Content-Type": "application/xml"})
    assert r.status_code == 200 and r.json()["format"] == "peppol-bis-3"
    assert r.json()["invoice"]["seller"]["name"] == "Seller BV"


def test_api_key(monkeypatch):
    monkeypatch.setenv("EINVOICE_API_KEYS", "secret1")
    assert client.post("/v1/validate", json=base()).status_code == 401
    assert client.post("/v1/validate", json=base(), headers={"X-API-Key": "secret1"}).status_code == 200
