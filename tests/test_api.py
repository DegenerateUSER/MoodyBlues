from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.auth import Principal
from backend.config import settings
from backend.main import (
    Services,
    UploadBodyLimitMiddleware,
    create_app,
    current_principal,
)


def owner() -> Principal:
    return Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role="owner",
        auth_session_id="test",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


class FakeKnowledge:
    def __init__(self):
        self.path = None
        self.filename = None

    async def upload_document(self, _tenant_id, path, filename):
        self.path = Path(path)
        self.filename = filename
        assert self.path.exists()
        return uuid4()


class FakeAuthenticator:
    async def verify(self, _token):
        raise AssertionError("missing bearer token must be rejected before verification")


def test_health_is_public_but_settings_require_authentication():
    config = replace(settings, ENVIRONMENT="test")
    services = Services(config)
    app = create_app(config, services)
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in health.headers["content-security-policy"]
        assert client.get("/api/settings").status_code == 503
        schema = client.get("/api/docs").status_code
        assert schema == 200
        assert "HTTPBearer" in app.openapi()["components"]["securitySchemes"]


def test_missing_bearer_token_returns_401_when_auth_is_ready():
    config = replace(settings, ENVIRONMENT="test")
    services = Services(config)
    services.database = SimpleNamespace(available=True)
    services.authenticator = FakeAuthenticator()
    app = create_app(config, services)
    with TestClient(app) as client:
        assert client.get("/api/settings").status_code == 401


def test_upload_uses_generated_path_and_sanitized_display_name():
    config = replace(settings, ENVIRONMENT="test", MAX_UPLOAD_BYTES=1024)
    services = Services(config)
    fake = FakeKnowledge()
    services.knowledge = fake
    app = create_app(config, services)
    app.dependency_overrides[current_principal] = owner

    with TestClient(app) as client:
        response = client.post(
            "/api/knowledge/upload",
            files={"file": ("../../evil.txt", b"safe text", "text/plain")},
        )
    assert response.status_code == 201
    assert response.json()["filename"] == "evil.txt"
    assert fake.filename == "evil.txt"
    assert fake.path.name != "evil.txt"
    assert not fake.path.exists()


def test_upload_limit_rejects_oversized_body():
    config = replace(settings, ENVIRONMENT="test", MAX_UPLOAD_BYTES=4)
    services = Services(config)
    services.knowledge = FakeKnowledge()
    app = create_app(config, services)
    app.dependency_overrides[current_principal] = owner

    with TestClient(app) as client:
        response = client.post(
            "/api/knowledge/upload",
            files={"file": ("large.txt", b"12345", "text/plain")},
        )
    assert response.status_code == 413


def test_tenant_azure_scope_has_no_self_service_write_route():
    config = replace(settings, ENVIRONMENT="test")
    services = Services(config)
    app = create_app(config, services)
    app.dependency_overrides[current_principal] = owner

    with TestClient(app) as client:
        response = client.put(
            "/api/tenant",
            json={
                "azure_subscription_id": str(uuid4()),
                "allowed_resource_groups": ["*"],
            },
        )
    assert response.status_code == 405


async def test_chunked_upload_is_limited_before_application_parsing():
    called = False

    async def application(_scope, _receive, _send):
        nonlocal called
        called = True

    middleware = UploadBodyLimitMiddleware(application, maximum_bytes=4)
    messages = iter(
        [
            {"type": "http.request", "body": b"a" * 600_000, "more_body": True},
            {"type": "http.request", "body": b"b" * 600_000, "more_body": False},
        ]
    )
    responses = []

    async def receive():
        return next(messages)

    async def send(message):
        responses.append(message)

    await middleware(
        {"type": "http", "path": "/api/knowledge/upload", "headers": []},
        receive,
        send,
    )
    assert not called
    assert responses[0]["status"] == 413
