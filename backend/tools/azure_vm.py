"""
MoodyBlues — Azure Virtual Machine tools for the LangGraph agent.

Tools:
  - list_azure_vms: List all VMs across all resource groups
  - get_vm_details: Get detailed info about a specific VM
  - start_azure_vm: Start a stopped/deallocated VM
  - stop_azure_vm: Deallocate a running VM
"""

from langchain_core.tools import tool
from azure.mgmt.compute import ComputeManagementClient
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

from backend.config import settings


def _get_compute_client() -> ComputeManagementClient:
    """Create an authenticated ComputeManagementClient."""
    credential = settings.get_azure_credential()
    return ComputeManagementClient(credential, settings.AZURE_SUBSCRIPTION_ID)


def _get_power_state(statuses: list) -> str:
    """Extract the power state from a VM's instance view statuses."""
    for status in statuses:
        if status.code.startswith("PowerState/"):
            return status.code.replace("PowerState/", "")
    return "unknown"


@tool
def list_azure_vms() -> str:
    """List all Azure Virtual Machines in the subscription with their name, resource group, location, and power state."""
    try:
        client = _get_compute_client()
        vms = list(client.virtual_machines.list_all())

        if not vms:
            return "No virtual machines found in this subscription."

        results = []
        for vm in vms:
            # Resource group is extracted from the VM's ID
            # ID format: /subscriptions/.../resourceGroups/<rg>/providers/...
            rg = vm.id.split("/resourceGroups/")[1].split("/")[0]

            # Get instance view for power state
            try:
                instance_view = client.virtual_machines.instance_view(rg, vm.name)
                power_state = _get_power_state(instance_view.statuses)
            except Exception:
                power_state = "unknown"

            results.append(
                f"• **{vm.name}** | Resource Group: {rg} | "
                f"Location: {vm.location} | State: {power_state}"
            )

        return f"Found {len(vms)} VM(s):\n" + "\n".join(results)

    except HttpResponseError as e:
        return f"Azure API error: {e.message}"
    except Exception as e:
        return f"Error listing VMs: {str(e)}"


@tool
def get_vm_details(resource_group: str, vm_name: str) -> str:
    """Get detailed information about a specific Azure VM including size, OS, IP address, and status.

    Args:
        resource_group: The name of the resource group containing the VM.
        vm_name: The name of the virtual machine.
    """
    try:
        client = _get_compute_client()

        # Get VM with instance view
        vm = client.virtual_machines.get(
            resource_group, vm_name, expand="instanceView"
        )

        # Basic info
        os_type = vm.storage_profile.os_disk.os_type if vm.storage_profile.os_disk else "unknown"
        vm_size = vm.hardware_profile.vm_size if vm.hardware_profile else "unknown"

        # Power state
        power_state = "unknown"
        if vm.instance_view and vm.instance_view.statuses:
            power_state = _get_power_state(vm.instance_view.statuses)

        # OS disk
        os_disk_name = vm.storage_profile.os_disk.name if vm.storage_profile.os_disk else "N/A"
        os_disk_size = vm.storage_profile.os_disk.disk_size_gb if vm.storage_profile.os_disk else "N/A"

        # Network interfaces
        nic_ids = []
        if vm.network_profile and vm.network_profile.network_interfaces:
            nic_ids = [nic.id.split("/")[-1] for nic in vm.network_profile.network_interfaces]

        # Data disks
        data_disk_count = len(vm.storage_profile.data_disks) if vm.storage_profile.data_disks else 0

        details = (
            f"**{vm.name}** — Details\n"
            f"• Resource Group: {resource_group}\n"
            f"• Location: {vm.location}\n"
            f"• Size: {vm_size}\n"
            f"• OS: {os_type}\n"
            f"• Power State: {power_state}\n"
            f"• OS Disk: {os_disk_name} ({os_disk_size} GB)\n"
            f"• Data Disks: {data_disk_count}\n"
            f"• NICs: {', '.join(nic_ids) if nic_ids else 'None'}"
        )

        # Tags
        if vm.tags:
            tag_str = ", ".join(f"{k}={v}" for k, v in vm.tags.items())
            details += f"\n• Tags: {tag_str}"

        return details

    except ResourceNotFoundError:
        return f"VM '{vm_name}' not found in resource group '{resource_group}'."
    except HttpResponseError as e:
        return f"Azure API error: {e.message}"
    except Exception as e:
        return f"Error getting VM details: {str(e)}"


@tool
def start_azure_vm(resource_group: str, vm_name: str) -> str:
    """Start a stopped or deallocated Azure VM. This is a destructive action — the agent should confirm with the user before calling this.

    Args:
        resource_group: The name of the resource group containing the VM.
        vm_name: The name of the virtual machine to start.
    """
    try:
        client = _get_compute_client()

        # Verify VM exists first
        try:
            client.virtual_machines.get(resource_group, vm_name)
        except ResourceNotFoundError:
            return f"VM '{vm_name}' not found in resource group '{resource_group}'."

        # Start the VM (this is a long-running operation)
        poller = client.virtual_machines.begin_start(resource_group, vm_name)
        poller.result()  # Wait for completion

        return f"VM '{vm_name}' in resource group '{resource_group}' has been started successfully."

    except HttpResponseError as e:
        return f"Azure API error starting VM: {e.message}"
    except Exception as e:
        return f"Error starting VM '{vm_name}': {str(e)}"


@tool
def stop_azure_vm(resource_group: str, vm_name: str) -> str:
    """Stop and deallocate an Azure VM. This stops billing for compute. This is a destructive action — the agent should confirm with the user before calling this.

    Args:
        resource_group: The name of the resource group containing the VM.
        vm_name: The name of the virtual machine to stop and deallocate.
    """
    try:
        client = _get_compute_client()

        # Verify VM exists first
        try:
            client.virtual_machines.get(resource_group, vm_name)
        except ResourceNotFoundError:
            return f"VM '{vm_name}' not found in resource group '{resource_group}'."

        # Deallocate the VM (stops billing — preferred over just power off)
        poller = client.virtual_machines.begin_deallocate(resource_group, vm_name)
        poller.result()  # Wait for completion

        return f"VM '{vm_name}' in resource group '{resource_group}' has been stopped and deallocated."

    except HttpResponseError as e:
        return f"Azure API error stopping VM: {e.message}"
    except Exception as e:
        return f"Error stopping VM '{vm_name}': {str(e)}"
