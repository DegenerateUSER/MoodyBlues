from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

import backend.tools.azure_storage as storage_tools
import backend.tools.azure_vm as vm_tools
from backend.auth import Principal
from backend.runtime import AgentRuntime, AgentSettings, ApprovalManager, runtime_scope


def runtime() -> AgentRuntime:
    principal = Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role="operator",
        auth_session_id="test",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        azure_subscription_id=str(uuid4()),
        allowed_resource_groups=frozenset({"production"}),
    )
    return AgentRuntime(
        principal,
        AgentSettings("voice", "", "", "", frozenset()),
        ApprovalManager(principal, 60),
    )


def test_vm_listing_uses_only_entitled_resource_groups(monkeypatch):
    calls = []
    vm = SimpleNamespace(
        id="/subscriptions/sub/resourceGroups/production/providers/Microsoft.Compute/virtualMachines/api",
        name="api",
        location="eastus",
        instance_view=SimpleNamespace(statuses=[SimpleNamespace(code="PowerState/running")]),
    )

    class Operations:
        def list(self, resource_group, **_kwargs):
            calls.append(resource_group)
            return [vm]

        def list_all(self, **_kwargs):
            pytest.fail("subscription-wide enumeration must not be used")

    client = SimpleNamespace(virtual_machines=Operations())
    monkeypatch.setattr(vm_tools, "_get_compute_client", lambda _subscription: client)

    with runtime_scope(runtime()):
        result = vm_tools.list_azure_vms.invoke({})

    assert calls == ["production"]
    assert "api" in result


def test_storage_listing_uses_only_entitled_resource_groups(monkeypatch):
    calls = []
    account = SimpleNamespace(
        id="/subscriptions/sub/resourceGroups/production/providers/Microsoft.Storage/storageAccounts/data",
        name="data",
        location="eastus",
        kind="StorageV2",
        sku=SimpleNamespace(name="Standard_LRS"),
    )

    class Operations:
        def list_by_resource_group(self, resource_group, **_kwargs):
            calls.append(resource_group)
            return [account]

        def list(self, **_kwargs):
            pytest.fail("subscription-wide enumeration must not be used")

    client = SimpleNamespace(storage_accounts=Operations())
    monkeypatch.setattr(storage_tools, "_management_client", lambda _subscription: client)

    with runtime_scope(runtime()):
        result = storage_tools.list_storage_accounts.invoke({})

    assert calls == ["production"]
    assert "data" in result
