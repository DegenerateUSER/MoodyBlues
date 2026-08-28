from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.auth import Principal
from backend.agent.graph import available_tools
from backend.config import settings
from backend.rate_limit import RateLimitExceeded, RateLimiter
from backend.runtime import ApprovalManager, AgentRuntime, AgentSettings, runtime_scope
from backend.tools.azure_common import validate_resource_group, validate_storage_account
from backend.tools.azure_vm import start_azure_vm


def principal(role: str = "operator") -> Principal:
    return Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role=role,
        auth_session_id="session",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        azure_subscription_id=str(uuid4()),
        allowed_resource_groups=frozenset({"production"}),
    )


def test_approval_is_exact_one_time_and_server_stored():
    actor = principal()
    approvals = ApprovalManager(actor, ttl_seconds=60)
    item = approvals.request(
        "stop_azure_vm",
        {"resource_group": "production", "vm_name": "api-1"},
        "Stop api-1",
    )
    stored, grant = approvals.decide(item.id, True)

    assert dict(stored.arguments) == {
        "resource_group": "production",
        "vm_name": "api-1",
    }
    assert grant and grant.fingerprint == item.fingerprint
    with pytest.raises(ValueError):
        approvals.decide(item.id, True)


def test_viewer_cannot_request_mutation():
    approvals = ApprovalManager(principal("viewer"), ttl_seconds=60)
    with pytest.raises(PermissionError):
        approvals.request("stop_azure_vm", {"vm_name": "api-1"}, "Stop api-1")


def test_tenant_resource_scope_and_storage_validation():
    actor = principal()
    runtime = AgentRuntime(
        actor,
        AgentSettings("voice", "", "", "", frozenset()),
        ApprovalManager(actor, 60),
    )
    with runtime_scope(runtime):
        assert validate_resource_group(runtime, "production") == "production"
        with pytest.raises(PermissionError):
            validate_resource_group(runtime, "another-tenant")
        assert validate_storage_account("validaccount1") == "validaccount1"
        for malicious in ("evil.example?x=", "evil.example#", "127.0.0.1:443?"):
            with pytest.raises(ValueError):
                validate_storage_account(malicious)


def test_tools_are_intersection_of_role_and_tenant_settings():
    actor = principal("viewer")
    runtime = AgentRuntime(
        actor,
        AgentSettings(
            "voice",
            "",
            "",
            "",
            frozenset({"list_azure_vms"}),
        ),
        ApprovalManager(actor, 60),
    )
    with runtime_scope(runtime):
        names = {tool.name for tool in available_tools()}
    assert "list_azure_vms" not in names
    assert "stop_azure_vm" not in names
    assert "recall_preferences" in names


def test_mutation_tool_only_creates_pending_approval():
    actor = principal("operator")
    approvals = ApprovalManager(actor, 60)
    runtime = AgentRuntime(
        actor,
        AgentSettings("voice", "", "", "", frozenset()),
        approvals,
    )
    with runtime_scope(runtime):
        result = start_azure_vm.invoke(
            {"resource_group": "production", "vm_name": "api-1"}
        )
    assert "Approval required" in result
    assert approvals.latest().tool_name == "start_azure_vm"


@pytest.mark.asyncio
async def test_local_token_bucket_enforces_capacity():
    limiter = RateLimiter(redis_url="", fail_closed=False)
    await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    with pytest.raises(RateLimitExceeded) as exc:
        await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    assert exc.value.retry_after > 0


def test_static_paths_are_absolute():
    config = replace(settings, ENVIRONMENT="test")
    assert config.STATIC_DIR.is_absolute()
    assert config.STATIC_DIR.name == "static"
