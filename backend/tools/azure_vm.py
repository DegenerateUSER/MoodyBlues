"""Tenant-scoped Azure Virtual Machine tools."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.mgmt.compute import ComputeManagementClient
from langchain_core.tools import tool

from backend.config import settings
from backend.runtime import ApprovalGrant, validate_grant
from backend.tools.azure_common import (
    azure_runtime,
    credential,
    request_options,
    resource_group_from_id,
    validate_resource_group,
    validate_vm_name,
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=32)
def _get_compute_client(subscription_id: str) -> ComputeManagementClient:
    return ComputeManagementClient(credential(), subscription_id)


def _get_power_state(statuses: list) -> str:
    for status in statuses:
        if status.code and status.code.startswith("PowerState/"):
            return status.code.replace("PowerState/", "")
    return "unknown"


@tool
def list_azure_vms() -> str:
    """List VMs in the tenant's allowed subscription and resource groups."""

    try:
        runtime, subscription_id = azure_runtime()
        client = _get_compute_client(subscription_id)
        groups = runtime.principal.allowed_resource_groups
        if "*" in groups:
            vms = list(client.virtual_machines.list_all(status_only="true", **request_options()))
        else:
            vms = [
                vm
                for group in sorted(groups)
                for vm in client.virtual_machines.list(
                    group, expand="instanceView", **request_options()
                )
            ]
        if not vms:
            return "No virtual machines found in this tenant's Azure scope."

        output = []
        for vm in vms:
            resource_group = resource_group_from_id(vm.id)
            power_state = (
                _get_power_state(vm.instance_view.statuses)
                if vm.instance_view and vm.instance_view.statuses
                else "unknown"
            )
            output.append(
                f"• **{vm.name}** | Resource Group: {resource_group} | "
                f"Location: {vm.location} | State: {power_state}"
            )
        return f"Found {len(vms)} VM(s):\n" + "\n".join(output)
    except HttpResponseError as exc:
        logger.warning("azure_vm_list_failed status=%s", exc.status_code)
        return "Unable to list VMs because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to list VMs: {exc}"


@tool
def get_vm_details(resource_group: str, vm_name: str) -> str:
    """Get a VM's size, OS, disks, network interfaces, tags, and status."""

    try:
        runtime, subscription_id = azure_runtime()
        resource_group = validate_resource_group(runtime, resource_group)
        vm_name = validate_vm_name(vm_name)
        client = _get_compute_client(subscription_id)
        vm = client.virtual_machines.get(
            resource_group,
            vm_name,
            expand="instanceView",
            **request_options(),
        )
        os_disk = vm.storage_profile.os_disk
        power_state = (
            _get_power_state(vm.instance_view.statuses)
            if vm.instance_view and vm.instance_view.statuses
            else "unknown"
        )
        nic_ids = (
            [nic.id.rsplit("/", 1)[-1] for nic in (vm.network_profile.network_interfaces or [])]
            if vm.network_profile
            else []
        )
        details = [
            f"**{vm.name}** — Details",
            f"• Resource Group: {resource_group}",
            f"• Location: {vm.location}",
            f"• Size: {vm.hardware_profile.vm_size if vm.hardware_profile else 'unknown'}",
            f"• OS: {os_disk.os_type if os_disk else 'unknown'}",
            f"• Power State: {power_state}",
            f"• OS Disk: {os_disk.name if os_disk else 'N/A'} "
            f"({os_disk.disk_size_gb if os_disk else 'N/A'} GB)",
            f"• Data Disks: {len(vm.storage_profile.data_disks or [])}",
            f"• NICs: {', '.join(nic_ids) if nic_ids else 'None'}",
        ]
        if vm.tags:
            tags = ", ".join(f"{key}={value}" for key, value in vm.tags.items())
            details.append(f"• Tags: {tags}")
        return "\n".join(details)
    except ResourceNotFoundError:
        return f"VM '{vm_name}' not found in resource group '{resource_group}'."
    except HttpResponseError as exc:
        logger.warning("azure_vm_details_failed status=%s", exc.status_code)
        return "Unable to get VM details because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to get VM details: {exc}"


@tool
def start_azure_vm(resource_group: str, vm_name: str) -> str:
    """Request explicit user approval to start a stopped Azure VM."""

    return _request_vm_approval("start_azure_vm", resource_group, vm_name)


@tool
def stop_azure_vm(resource_group: str, vm_name: str) -> str:
    """Request explicit user approval to stop and deallocate an Azure VM."""

    return _request_vm_approval("stop_azure_vm", resource_group, vm_name)


def _request_vm_approval(tool_name: str, resource_group: str, vm_name: str) -> str:
    try:
        runtime, subscription_id = azure_runtime("azure.mutate")
        resource_group = validate_resource_group(runtime, resource_group)
        vm_name = validate_vm_name(vm_name)
        verb = "Start" if tool_name == "start_azure_vm" else "Stop and deallocate"
        resource_id = (
            f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
            f"/providers/Microsoft.Compute/virtualMachines/{vm_name}"
        )
        approval = runtime.approvals.request(
            tool_name,
            {
                "subscription_id": subscription_id,
                "resource_group": resource_group,
                "vm_name": vm_name,
                "resource_id": resource_id,
            },
            f"{verb} {resource_id}",
        )
        return f"Approval required (request {approval.id}). Do not claim the operation completed."
    except (ValueError, PermissionError) as exc:
        return f"Unable to request VM operation: {exc}"


def execute_approved_vm_action(
    tool_name: str,
    arguments: dict[str, Any],
    grant: ApprovalGrant,
) -> tuple[str, str]:
    """Execute immutable server-stored arguments after one-time approval."""

    runtime = validate_grant(grant, tool_name, arguments)
    _, subscription_id = azure_runtime("azure.mutate")
    if arguments.get("subscription_id") != subscription_id:
        raise PermissionError("Azure subscription entitlement changed after approval.")
    resource_group = validate_resource_group(runtime, str(arguments["resource_group"]))
    vm_name = validate_vm_name(str(arguments["vm_name"]))
    expected_resource_id = (
        f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
        f"/providers/Microsoft.Compute/virtualMachines/{vm_name}"
    )
    if arguments.get("resource_id") != expected_resource_id:
        raise PermissionError("Approved Azure resource identifier is invalid.")
    client = _get_compute_client(subscription_id)

    try:
        client.virtual_machines.get(resource_group, vm_name, **request_options())
        if runtime.cancellation.is_set():
            return "cancelled", "Operation was cancelled before Azure accepted it."
        if tool_name == "start_azure_vm":
            poller = client.virtual_machines.begin_start(
                resource_group, vm_name, **request_options()
            )
            completed = f"VM '{vm_name}' was started."
        elif tool_name == "stop_azure_vm":
            poller = client.virtual_machines.begin_deallocate(
                resource_group, vm_name, **request_options()
            )
            completed = f"VM '{vm_name}' was stopped and deallocated."
        else:
            raise ValueError("Unsupported approved operation.")

        try:
            poller.result(timeout=settings.AZURE_OPERATION_TIMEOUT_SECONDS)
            return "completed", completed
        except TimeoutError:
            return "accepted", (
                f"Azure accepted the {tool_name} operation for VM '{vm_name}', "
                "but it is still in progress."
            )
    except ResourceNotFoundError:
        return (
            "failed",
            f"VM '{vm_name}' no longer exists in resource group '{resource_group}'.",
        )
    except HttpResponseError as exc:
        logger.warning(
            "azure_vm_mutation_failed tool=%s status=%s",
            tool_name,
            exc.status_code,
        )
        return "failed", "Azure rejected the approved VM operation."
