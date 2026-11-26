from fastapi.testclient import TestClient
from main import app

# клиент без "with": lifespan не запускается — БД для этих тестов не нужна
client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_replica_headers():
    r = client.get("/health")
    assert "X-Served-By" in r.headers
    assert "X-App-Version" in r.headers


def test_version():
    r = client.get("/version")
    assert set(r.json()) == {"version", "host"}
