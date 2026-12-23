import os
import time
from pathlib import Path

import psycopg
import pytest

os.environ.update(ADMIN_PASSWORD="right-password", SESSION_SECRET="test-secret-" + "x" * 32, BACKGROUND="0", OPENAI_API_KEY="test")
_admin = os.environ["TEST_ADMIN_URL"]
# Tests never write to the real database
os.environ["DATABASE_URL"] = _admin.rsplit("/", 1)[0] + "/cz_test"
with psycopg.connect(_admin, autocommit=True) as conn:
    conn.execute("DROP DATABASE IF EXISTS cz_test WITH (FORCE)")
    conn.execute("CREATE DATABASE cz_test")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, net  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def _server():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def anon(_server):
    _server.cookies.clear()
    auth._fails.clear()
    return _server


@pytest.fixture
def client(anon):
    tables = "cases, images, optouts, posts, craft, tracks"
    db.rows(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
    assert anon.post("/api/login", json={"password": "right-password"}).status_code == 200
    return anon


@pytest.fixture
def case(client):
    return client.post("/api/cases", json={"title": "Test case"}).json()["id"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(method, url, **_):
        raise AssertionError(f"real network request in a test: {method} {url}")
    monkeypatch.setattr(net, "request", blocked)


@pytest.fixture(scope="session")
def group_photo() -> bytes:
    import insightface
    return (Path(insightface.__file__).parent / "data/images/t1.jpg").read_bytes()


@pytest.fixture(scope="session")
def people(group_photo):
    """Adult faces in the group photo: [(single-person JPEG, Face)]."""
    import cv2

    from app.faces import engine
    img = engine.load(group_photo)
    found = []
    for f in engine.detect(group_photo):
        x1, y1, x2, y2 = f.box
        pad = int(0.35 * (y2 - y1))
        crop = img[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad]
        found.append((cv2.imencode(".jpg", cv2.resize(crop, None, fx=2, fy=2))[1].tobytes(), f))
    return [p for p in found if not p[1].minor]


def wait_for(check, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("timeout")
