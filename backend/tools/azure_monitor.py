"""
MoodyBlues — Azure Monitor tools for the LangGraph agent.

Tools:
  - get_vm_cpu_usage: Get CPU percentage for a VM over the last hour
"""

from datetime import datetime, timedelta, timezone

from langchain_core.tools import tool
from azure.mgmt.monitor import MonitorManagementClient
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

from backend.config import settings


def _get_monitor_client() -> MonitorManagementClient:
    """Create an authenticated MonitorManagementClient."""
    credential = settings.get_azure_credential()
    return MonitorManagementClient(credential, settings.AZURE_SUBSCRIPTION_ID)


@tool
def get_vm_cpu_usage(resource_group: str, vm_name: str) -> str:
    """Get the average CPU usage percentage for an Azure VM over the last 1 hour, sampled every 5 minutes.

    Args:
        resource_group: The name of the resource group containing the VM.
        vm_name: The name of the virtual machine.
    """
    try:
        client = _get_monitor_client()

        # Build the resource URI for the VM
        resource_uri = (
            f"/subscriptions/{settings.AZURE_SUBSCRIPTION_ID}"
            f"/resourceGroups/{resource_group}"
            f"/providers/Microsoft.Compute/virtualMachines/{vm_name}"
        )

        # Time range: last 1 hour
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(hours=1)
        timespan = f"{start_time.isoformat()}/{end_time.isoformat()}"

        # Query CPU metric
        metrics = client.metrics.list(
            resource_uri=resource_uri,
            metricnames="Percentage CPU",
            timespan=timespan,
            interval="PT5M",  # 5-minute intervals
            aggregation="Average",
        )

        # Parse the metric data
        data_points = []
        for metric in metrics.value:
            for ts in metric.timeseries:
                for dp in ts.data:
                    if dp.average is not None:
                        data_points.append(
                            {
                                "time": dp.time_stamp.strftime("%H:%M"),
                                "cpu": round(dp.average, 1),
                            }
                        )

        if not data_points:
            return (
                f"No CPU data available for VM '{vm_name}' in the last hour. "
                "The VM may be deallocated or metrics may not be enabled."
            )

        # Calculate overall average
        avg_cpu = sum(dp["cpu"] for dp in data_points) / len(data_points)

        # Build response
        lines = [
            f"**CPU Usage for '{vm_name}'** (last 1 hour, 5-min intervals):",
            f"• Overall Average: {avg_cpu:.1f}%",
            "",
            "Time  | CPU %",
            "------|------",
        ]
        for dp in data_points:
            bar = "█" * int(dp["cpu"] / 5)  # Simple visual bar
            lines.append(f"{dp['time']} | {dp['cpu']:5.1f}% {bar}")

        # Add a quick assessment
        if avg_cpu < 10:
            lines.append(f"\n💤 VM is mostly idle (avg {avg_cpu:.1f}%).")
        elif avg_cpu < 50:
            lines.append(f"\n✅ Normal load (avg {avg_cpu:.1f}%).")
        elif avg_cpu < 80:
            lines.append(f"\n⚠️ Moderate load (avg {avg_cpu:.1f}%).")
        else:
            lines.append(f"\n🔥 High CPU usage (avg {avg_cpu:.1f}%)! Consider scaling up.")

        return "\n".join(lines)

    except ResourceNotFoundError:
        return f"VM '{vm_name}' not found in resource group '{resource_group}'."
    except HttpResponseError as e:
        return f"Azure Monitor API error: {e.message}"
    except Exception as e:
        return f"Error getting CPU metrics: {str(e)}"
