import pytest
from fastapi.testclient import TestClient

from src.main import create_app
from tests.conftest import make_settings

PROD = {
    "environment": "prod",
    "cookie_secure": True,
    "database_url": "postgresql+asyncpg://u:p@localhost/db",
    "redis_url": "redis://localhost:6379/0",
    "secret_key": "x" * 32,
    "gemini_api_key": "g-key",
    "gemini_model": "gemini-model-id",
}


def test_health() -> None:
    with TestClient(create_app(make_settings())) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_docs_hidden_in_prod() -> None:
    with TestClient(create_app(make_settings(**PROD))) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_prod_refuses_to_boot_without_its_settings() -> None:
    with pytest.raises(ValueError, match="REDIS_URL"):
        make_settings(**{**PROD, "redis_url": ""})


def test_auth_is_off_in_prod_without_email_settings() -> None:
    # D-07: without RESEND_API_KEY and EMAIL_FROM the only mailer is the console one, which would print
    # codes to the prod log.
    with TestClient(create_app(make_settings(**PROD))) as client:
        response = client.get("/api/v1/auth/session")
    assert response.status_code == 503
