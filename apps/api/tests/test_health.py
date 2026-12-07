from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **{"environment": "test", **overrides})  # type: ignore[arg-type, call-arg]


def test_health() -> None:
    with TestClient(create_app(make_settings())) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_docs_hidden_in_prod() -> None:
    with TestClient(create_app(make_settings(environment="prod"))) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
