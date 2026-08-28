from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from backend.agent.graph import available_tools
from backend.auth import Principal
from backend.config import settings
from backend.rate_limit import RateLimiter, RateLimitExceeded
from backend.runtime import AgentRuntime, AgentSettings, ApprovalManager, runtime_scope
from backend.tools.azure_common import validate_resource_group, validate_storage_account
from backend.tools.azure_vm import execute_approved_vm_action, start_azure_vm


def principal(role: str = "operator") -> Principal:
    return Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role=role,
        auth_session_id="session",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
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
        result = start_azure_vm.invoke({"resource_group": "production", "vm_name": "api-1"})
    assert "Approval required" in result
    pending = approvals.latest()
    assert pending.tool_name == "start_azure_vm"
    assert pending.arguments["subscription_id"] == actor.azure_subscription_id
    assert pending.arguments["resource_id"].startswith(
        f"/subscriptions/{actor.azure_subscription_id}/"
    )


def test_approval_cannot_move_to_another_subscription():
    actor = principal("operator")
    approvals = ApprovalManager(actor, 60)
    original_runtime = AgentRuntime(
        actor,
        AgentSettings("voice", "", "", "", frozenset()),
        approvals,
    )
    with runtime_scope(original_runtime):
        start_azure_vm.invoke({"resource_group": "production", "vm_name": "api-1"})
    item, grant = approvals.decide(approvals.latest().id, True)

    changed = Principal(
        user_id=actor.user_id,
        tenant_id=actor.tenant_id,
        role=actor.role,
        auth_session_id=actor.auth_session_id,
        expires_at=actor.expires_at,
        azure_subscription_id=str(uuid4()),
        allowed_resource_groups=actor.allowed_resource_groups,
    )
    changed_runtime = AgentRuntime(
        changed,
        AgentSettings("voice", "", "", "", frozenset()),
        approvals,
    )
    with runtime_scope(changed_runtime), pytest.raises(PermissionError):
        execute_approved_vm_action(
            item.tool_name,
            dict(item.arguments),
            grant,
        )


@pytest.mark.asyncio
async def test_local_token_bucket_enforces_capacity():
    limiter = RateLimiter(redis_url="", fail_closed=False)
    await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    with pytest.raises(RateLimitExceeded) as exc:
        await limiter.consume("turn", "user", capacity=2, period_seconds=60)
    assert exc.value.retry_after > 0


@pytest.mark.asyncio
async def test_token_bucket_charges_variable_cost():
    limiter = RateLimiter(redis_url="", fail_closed=False)
    await limiter.consume("speech", "user", capacity=10, period_seconds=60, cost=9)
    with pytest.raises(RateLimitExceeded):
        await limiter.consume("speech", "user", capacity=10, period_seconds=60, cost=2)


@pytest.mark.asyncio
async def test_local_connection_lease_can_heartbeat_at_capacity():
    limiter = RateLimiter(redis_url="", fail_closed=False)
    await limiter.acquire("socket", "user", "one", limit=2)
    await limiter.acquire("socket", "user", "two", limit=2)
    await limiter.acquire("socket", "user", "one", limit=2)
    with pytest.raises(RateLimitExceeded):
        await limiter.acquire("socket", "user", "three", limit=2)


def test_static_paths_are_absolute():
    config = replace(settings, ENVIRONMENT="test")
    assert config.STATIC_DIR.is_absolute()
    assert config.STATIC_DIR.name == "static"
