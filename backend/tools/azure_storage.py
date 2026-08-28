"""Tenant-scoped Azure Storage tools with trusted endpoint resolution."""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from itertools import islice
from urllib.parse import urlsplit

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.mgmt.storage import StorageManagementClient
from azure.storage.blob import BlobServiceClient
from langchain_core.tools import tool

from backend.tools.azure_common import (
    azure_runtime,
    credential,
    request_options,
    resource_group_from_id,
    validate_storage_account,
)

_CONTAINER_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])$")
logger = logging.getLogger(__name__)


@lru_cache(maxsize=32)
def _management_client(subscription_id: str) -> StorageManagementClient:
    return StorageManagementClient(credential(), subscription_id)


def _container_name(value: str) -> str:
    value = value.strip()
    if not _CONTAINER_NAME.fullmatch(value):
        raise ValueError("Invalid Azure blob container name.")
    return value


def _scoped_accounts(runtime, client):
    groups = runtime.principal.allowed_resource_groups
    if "*" in groups:
        yield from client.storage_accounts.list(**request_options())
        return
    for group in sorted(groups):
        yield from client.storage_accounts.list_by_resource_group(group, **request_options())


def _resolve_account(account_name: str) -> tuple[str, str]:
    """Resolve a user-supplied account name through ARM, never URL interpolation."""

    runtime, subscription_id = azure_runtime()
    account_name = validate_storage_account(account_name)
    client = _management_client(subscription_id)
    for account in _scoped_accounts(runtime, client):
        if account.name != account_name:
            continue
        resource_group = resource_group_from_id(account.id)
        if not runtime.principal.allows_resource_group(resource_group):
            raise PermissionError("Storage account is outside this tenant's allowed scope.")
        endpoint = account.primary_endpoints.blob if account.primary_endpoints else None
        parsed = urlsplit(endpoint or "")
        if parsed.scheme != "https" or not parsed.hostname or parsed.username:
            raise ValueError("Azure returned an invalid storage endpoint.")
        return endpoint, resource_group
    raise ResourceNotFoundError(f"Storage account '{account_name}' was not found.")


@tool
def list_storage_accounts() -> str:
    """List storage accounts in the tenant's allowed Azure scope."""

    try:
        runtime, subscription_id = azure_runtime()
        accounts = list(_scoped_accounts(runtime, _management_client(subscription_id)))
        if not accounts:
            return "No storage accounts found in this tenant's Azure scope."
        rows = [
            f"• **{account.name}** | Resource Group: {resource_group_from_id(account.id)} | "
            f"Location: {account.location} | Kind: {account.kind or 'unknown'} | "
            f"SKU: {account.sku.name if account.sku else 'unknown'}"
            for account in accounts
        ]
        return f"Found {len(accounts)} storage account(s):\n" + "\n".join(rows)
    except HttpResponseError as exc:
        logger.warning("azure_storage_accounts_failed status=%s", exc.status_code)
        return "Unable to list storage accounts because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to list storage accounts: {exc}"


@tool
def list_containers(account_name: str) -> str:
    """List up to 100 containers in an allowed Azure Storage account."""

    try:
        account_name = validate_storage_account(account_name)
        endpoint, _ = _resolve_account(account_name)
        client = BlobServiceClient(endpoint, credential=credential())
        containers = list(islice(client.list_containers(**request_options()), 101))
        if not containers:
            return f"No containers found in storage account '{account_name}'."
        truncated = len(containers) > 100
        containers = containers[:100]
        rows = [
            f"• **{container['name']}** | Access: "
            f"{container.get('public_access') or 'private'} | "
            f"Last Modified: {container.get('last_modified', 'N/A')}"
            for container in containers
        ]
        suffix = " (first 100; refine the request)" if truncated else ""
        return f"Found {len(containers)} container(s){suffix}:\n" + "\n".join(rows)
    except ResourceNotFoundError:
        return f"Storage account '{account_name}' not found in this tenant's scope."
    except HttpResponseError as exc:
        logger.warning("azure_containers_failed status=%s", exc.status_code)
        return "Unable to list containers because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to list containers: {exc}"


@tool
def list_blobs(account_name: str, container_name: str) -> str:
    """List up to 50 blobs in an allowed storage account and container."""

    try:
        account_name = validate_storage_account(account_name)
        container_name = _container_name(container_name)
        endpoint, _ = _resolve_account(account_name)
        container = BlobServiceClient(endpoint, credential=credential()).get_container_client(
            container_name
        )
        blobs = list(islice(container.list_blobs(**request_options()), 51))
        if not blobs:
            return f"No blobs found in container '{container_name}'."
        truncated = len(blobs) > 50
        blobs = blobs[:50]
        shown_size = sum(blob.size or 0 for blob in blobs)
        rows = [f"• {blob.name} ({(blob.size or 0) / 1024:.1f} KB)" for blob in blobs]
        suffix = "first 50" if truncated else f"{len(blobs)}"
        return f"Showing {suffix} blob(s) ({shown_size / 1024 / 1024:.2f} MB shown):\n" + "\n".join(
            rows
        )
    except ResourceNotFoundError:
        return f"Storage account or container '{container_name}' was not found."
    except HttpResponseError as exc:
        logger.warning("azure_blobs_failed status=%s", exc.status_code)
        return "Unable to list blobs because Azure rejected the request."
    except (ValueError, PermissionError) as exc:
        return f"Unable to list blobs: {exc}"
