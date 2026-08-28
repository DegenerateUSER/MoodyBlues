import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import backend.main as main
from backend.auth import Principal, TokenClaims
from backend.config import settings
from backend.runtime import get_runtime


class FakeAuthenticator:
    def __init__(self, claims):
        self.claims = claims

    async def verify(self, _token):
        return self.claims


class FakeDatabase:
    available = True
    client = object()

    def __init__(self, principal):
        self.principal = principal
        self.resolutions = 0

    async def ping(self):
        return True

    async def resolve_principal(self, _claims, _tenant_id):
        self.resolutions += 1
        return self.principal

    async def get_settings(self, _tenant_id):
        return {
            "tts_voice": "en-US-AriaNeural",
            "default_region": "",
            "default_resource_group": "",
            "system_prompt": "",
            "disabled_tools": [],
        }

    async def log_activity(self, *_args, **_kwargs):
        return None


class FakeMemory:
    def __init__(self, *_args):
        pass

    async def initialize(self):
        pass

    async def get_all_preferences(self):
        return {}

    async def get_recent_conversations(self, limit):
        return []

    async def add_turn(self, *_args):
        pass

    async def clear_conversations(self):
        pass

    @staticmethod
    def format_preferences_for_prompt(_preferences):
        return ""


class SlowAgent:
    def __init__(self):
        self.cancelled = False

    async def ainvoke(self, *_args, **_kwargs):
        runtime = get_runtime()
        await asyncio.to_thread(runtime.cancellation.wait)
        self.cancelled = True
        raise asyncio.CancelledError


def test_websocket_requires_authentication():
    config = replace(settings, ENVIRONMENT="test")
    services = main.Services(config)
    app = main.create_app(config, services)
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws"):
                pass
    assert exc.value.code == 4401


def test_interrupt_cancels_active_agent(monkeypatch):
    user_id, tenant_id = uuid4(), uuid4()
    expires = datetime.now(UTC) + timedelta(minutes=5)
    principal = Principal(
        user_id=user_id,
        tenant_id=tenant_id,
        role="owner",
        auth_session_id="test",
        expires_at=expires,
    )
    claims = TokenClaims(user_id, "test", expires, "token")
    config = replace(settings, ENVIRONMENT="test")
    services = main.Services(config)
    services.database = FakeDatabase(principal)
    services.authenticator = FakeAuthenticator(claims)
    slow_agent = SlowAgent()
    monkeypatch.setattr(main, "SupabaseMemory", FakeMemory)
    monkeypatch.setattr(main, "agent", slow_agent)
    app = main.create_app(config, services)

    with TestClient(app) as client:
        with client.websocket_connect(
            f"/ws?tenant_id={tenant_id}",
            subprotocols=["bearer", "token"],
            headers={"origin": "http://localhost:3000"},
        ) as websocket:
            assert websocket.receive_json()["status"] == "listening"
            websocket.send_json({"type": "text", "text": "slow request"})
            assert websocket.receive_json()["status"] == "processing"
            websocket.send_json({"type": "interrupt"})
            messages = [websocket.receive_json(), websocket.receive_json()]
            resolutions = services.database.resolutions
            websocket.send_json(
                {
                    "type": "approval_decision",
                    "id": str(uuid4()),
                    "approve": True,
                }
            )
            invalid_approval = websocket.receive_json()

    assert slow_agent.cancelled
    assert {message["type"] for message in messages} == {"audio_cancel", "status"}
    assert not any(message.get("type") == "response" for message in messages)
    assert invalid_approval["status"] == "expired"
    assert services.database.resolutions == resolutions
