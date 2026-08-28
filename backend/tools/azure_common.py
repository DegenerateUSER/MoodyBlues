"""Shared Azure client and tenant-scope enforcement."""

from __future__ import annotations

import re
from functools import lru_cache

from backend.config import settings
from backend.runtime import AgentRuntime, get_runtime

_RESOURCE_GROUP = re.compile(r"^[\w().-]{1,90}$", re.UNICODE)
_STORAGE_ACCOUNT = re.compile(r"^[a-z0-9]{3,24}$")
_VM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@lru_cache(maxsize=1)
def credential():
    return settings.get_azure_credential()


def azure_runtime(permission: str = "azure.read") -> tuple[AgentRuntime, str]:
    runtime = get_runtime()
    runtime.require(permission)
    subscription_id = runtime.principal.azure_subscription_id
    if not subscription_id:
        raise ValueError("No Azure subscription is configured for this tenant.")
    return runtime, subscription_id


def validate_resource_group_name(resource_group: str) -> str:
    resource_group = resource_group.strip()
    if not _RESOURCE_GROUP.fullmatch(resource_group) or resource_group.endswith("."):
        raise ValueError("Invalid Azure resource group name.")
    return resource_group


def validate_resource_group(runtime: AgentRuntime, resource_group: str) -> str:
    resource_group = validate_resource_group_name(resource_group)
    if not runtime.principal.allows_resource_group(resource_group):
        raise PermissionError("Resource group is outside this tenant's allowed scope.")
    return resource_group


def validate_storage_account(account_name: str) -> str:
    account_name = account_name.strip()
    if not _STORAGE_ACCOUNT.fullmatch(account_name):
        raise ValueError("Invalid Azure storage account name.")
    return account_name


def validate_vm_name(vm_name: str) -> str:
    vm_name = vm_name.strip()
    if not _VM_NAME.fullmatch(vm_name):
        raise ValueError("Invalid Azure virtual machine name.")
    return vm_name


def resource_group_from_id(resource_id: str) -> str:
    parts = resource_id.strip("/").split("/")
    lowered = [part.casefold() for part in parts]
    try:
        return parts[lowered.index("resourcegroups") + 1]
    except (ValueError, IndexError):
        raise ValueError("Azure returned an invalid resource identifier.") from None


def request_options() -> dict[str, int]:
    return {"connection_timeout": 5, "read_timeout": 30}
