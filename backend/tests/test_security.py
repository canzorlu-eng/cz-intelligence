import httpx
import psycopg
import pytest

from app import audit, auth, db, net
from app.exports import csv_response


def test_api_requires_login(anon):
    for path in ("/api/cases", "/api/audit", "/api/monitors", "/api/tracking/live", "/api/faces/options", "/api/agent/ontology"):
        assert anon.get(path).status_code == 401, path


def test_every_api_route_except_login_and_health_is_protected(anon):
    from app.main import app
    open_routes = {"/api/login", "/api/logout", "/api/health"}
    routes = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api") for m in r.methods if r.path not in open_routes]
    for method, path in routes:
        url = path.replace("{kind}", "air").replace("{ident}", "x")
        import re
        assert anon.request(method, re.sub(r"\{\w+\}", "1", url)).status_code == 401, (method, path)


def test_login_locks_after_five_failures(anon):
    codes = [anon.post("/api/login", json={"password": "wrong"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_tampered_or_expired_session_is_rejected(monkeypatch):
    token = auth.issue()
    assert auth.valid(token)
    assert not auth.valid("9" + token)
    assert not auth.valid("")
    monkeypatch.setattr(auth.time, "time", lambda: 9e9)
    assert not auth.valid(token)


def test_cross_origin_write_is_blocked(client):
    assert client.post("/api/cases", json={"title": "abc"}, headers={"origin": "http://evil.example"}).status_code == 403


def test_unknown_host_is_blocked(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "::ffff:127.0.0.1", "0.0.0.0", "192.168.1.1", "100.64.0.1", "64:ff9b::a00:1", "db"])
def test_internal_addresses_are_refused(host, monkeypatch):
    if host == "db":
        monkeypatch.setattr(net.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("172.18.0.2", 80))])
    with pytest.raises(net.BlockedAddress):
        net.public_ip(host, 80)


def test_host_with_one_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(net.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("10.0.0.1", 80))])
    with pytest.raises(net.BlockedAddress):
        net.public_ip("mixed.example", 80)


def test_http_client_itself_enforces_the_guard():
    with pytest.raises(httpx.TransportError):
        net._http.get("http://127.0.0.1:9/")


def test_audit_log_cannot_be_changed(client):
    audit.log("trial")
    with pytest.raises(psycopg.errors.RaiseException):
        db.rows("DELETE FROM audit")
    with pytest.raises(psycopg.errors.RaiseException):
        db.rows("UPDATE audit SET action = 'x'")


def test_csv_neutralizes_formulas():
    body = csv_response("a.csv", ["t"], [{"t": "=HYPERLINK(1)"}, {"t": "normal"}]).body.decode("utf-8-sig")
    assert body.splitlines() == ["t", "'=HYPERLINK(1)", "normal"]
