"""Tenant-scoped Azure Monitor tools."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.mgmt.monitor import MonitorManagementClient
from langchain_core.tools import tool

from backend.tools.azure_common import (
    azure_runtime,
    credential,
    request_options,
    validate_resource_group,
    validate_vm_name,
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=32)
def _monitor_client(subscription_id: str) -> MonitorManagementClient:
    return MonitorManagementClient(credential(), subscription_id)


@tool
def get_vm_cpu_usage(resource_group: str, vm_name: str) -> str:
    """Get average VM CPU usage over the last hour in five-minute intervals."""

    try:
        runtime, subscription_id = azure_runtime()
        resource_group = validate_resource_group(runtime, resource_group)
        vm_name = validate_vm_name(vm_name)
        resource_uri = (
            f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
            f"/providers/Microsoft.Compute/virtualMachines/{vm_name}"
        )
        end_time = datetime.now(UTC)
        start_time = end_time - timedelta(hours=1)
        metrics = _monitor_client(subscription_id).metrics.list(
            resource_uri=resource_uri,
            metricnames="Percentage CPU",
            timespan=f"{start_time.isoformat()}/{end_time.isoformat()}",
            interval="PT5M",
            aggregation="Average",
            **request_options(),
        )
        points = [
            {"time": point.time_stamp.strftime("%H:%M"), "cpu": round(point.average, 1)}
            for metric in metrics.value
            for series in metric.timeseries
            for point in series.data
            if point.average is not None
        ]
        if not points:
            return (
                f"No CPU data is available for VM '{vm_name}' in the last hour. "
                "It may be deallocated."
            )
        average = sum(point["cpu"] for point in points) / len(points)
        lines = [
            f"**CPU Usage for '{vm_name}'** (last hour):",
            f"• Overall Average: {average:.1f}%",
            "",
            "Time | CPU %",
            "-----|------",
            *[
                f"{point['time']} | {point['cpu']:5.1f}% {'█' * min(int(point['cpu'] / 5), 20)}"
                for point in points
            ],
        ]
        return "\n".join(lines)
    except ResourceNotFoundError:
        return f"VM '{vm_name}' not found in resource group '{resource_group}'."
    except HttpResponseError as exc:
        logger.warning("azure_monitor_failed status=%s", exc.status_code)
        return "Unable to get CPU metrics because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to get CPU metrics: {exc}"
