from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.auth import Principal
from backend.config import settings
from backend.main import Services, create_app, current_principal


def owner() -> Principal:
    return Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role="owner",
        auth_session_id="test",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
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


def test_health_is_public_but_settings_require_authentication():
    config = replace(settings, ENVIRONMENT="test")
    services = Services(config)
    app = create_app(config, services)
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/settings").status_code == 503
        schema = client.get("/api/docs").status_code
        assert schema == 200
        assert "HTTPBearer" in app.openapi()["components"]["securitySchemes"]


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
