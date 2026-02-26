"""
MoodyBlues — Azure Storage tools for the LangGraph agent.

Tools:
  - list_storage_accounts: List all storage accounts in the subscription
  - list_containers: List containers in a storage account
  - list_blobs: List blobs in a specific container
"""

from langchain_core.tools import tool
from azure.mgmt.storage import StorageManagementClient
from azure.storage.blob import BlobServiceClient
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

from backend.config import settings


def _get_storage_mgmt_client() -> StorageManagementClient:
    """Create an authenticated StorageManagementClient."""
    credential = settings.get_azure_credential()
    return StorageManagementClient(credential, settings.AZURE_SUBSCRIPTION_ID)


@tool
def list_storage_accounts() -> str:
    """List all Azure Storage Accounts in the subscription with their name, resource group, location, and kind."""
    try:
        client = _get_storage_mgmt_client()
        accounts = list(client.storage_accounts.list())

        if not accounts:
            return "No storage accounts found in this subscription."

        results = []
        for acct in accounts:
            rg = acct.id.split("/resourceGroups/")[1].split("/")[0]
            kind = acct.kind if acct.kind else "unknown"
            sku = acct.sku.name if acct.sku else "unknown"

            results.append(
                f"• **{acct.name}** | Resource Group: {rg} | "
                f"Location: {acct.location} | Kind: {kind} | SKU: {sku}"
            )

        return f"Found {len(accounts)} storage account(s):\n" + "\n".join(results)

    except HttpResponseError as e:
        return f"Azure API error: {e.message}"
    except Exception as e:
        return f"Error listing storage accounts: {str(e)}"


@tool
def list_containers(account_name: str) -> str:
    """List all blob containers in a specific Azure Storage Account.

    Args:
        account_name: The name of the storage account.
    """
    try:
        credential = settings.get_azure_credential()

        # Use the blob endpoint to list containers
        account_url = f"https://{account_name}.blob.core.windows.net"
        blob_client = BlobServiceClient(account_url, credential=credential)

        containers = list(blob_client.list_containers())

        if not containers:
            return f"No containers found in storage account '{account_name}'."

        results = []
        for container in containers:
            access = container.get("public_access", "private") or "private"
            last_modified = container.get("last_modified", "N/A")
            results.append(
                f"• **{container['name']}** | Access: {access} | Last Modified: {last_modified}"
            )

        return (
            f"Found {len(containers)} container(s) in '{account_name}':\n"
            + "\n".join(results)
        )

    except ResourceNotFoundError:
        return f"Storage account '{account_name}' not found."
    except HttpResponseError as e:
        if "AuthorizationFailure" in str(e) or "AuthorizationPermissionMismatch" in str(e):
            return (
                f"Access denied to storage account '{account_name}'. "
                "You may need the 'Storage Blob Data Reader' role assigned to your account."
            )
        return f"Azure API error: {e.message}"
    except Exception as e:
        return f"Error listing containers in '{account_name}': {str(e)}"


@tool
def list_blobs(account_name: str, container_name: str) -> str:
    """List blobs in a specific container of an Azure Storage Account. Shows name and size.

    Args:
        account_name: The name of the storage account.
        container_name: The name of the blob container.
    """
    try:
        credential = settings.get_azure_credential()

        account_url = f"https://{account_name}.blob.core.windows.net"
        blob_client = BlobServiceClient(account_url, credential=credential)
        container_client = blob_client.get_container_client(container_name)

        blobs = list(container_client.list_blobs())

        if not blobs:
            return f"No blobs found in container '{container_name}' of account '{account_name}'."

        results = []
        total_size = 0
        for blob in blobs[:50]:  # Limit to 50 to avoid flooding
            size_kb = (blob.size or 0) / 1024
            total_size += blob.size or 0
            results.append(f"• {blob.name} ({size_kb:.1f} KB)")

        total_size_mb = total_size / (1024 * 1024)
        header = (
            f"Found {len(blobs)} blob(s) in '{container_name}' "
            f"(total: {total_size_mb:.2f} MB)"
        )
        if len(blobs) > 50:
            header += f" — showing first 50 of {len(blobs)}"

        return header + ":\n" + "\n".join(results)

    except ResourceNotFoundError:
        return f"Container '{container_name}' not found in storage account '{account_name}'."
    except HttpResponseError as e:
        if "AuthorizationFailure" in str(e) or "AuthorizationPermissionMismatch" in str(e):
            return (
                f"Access denied to container '{container_name}'. "
                "You may need the 'Storage Blob Data Reader' role."
            )
        return f"Azure API error: {e.message}"
    except Exception as e:
        return f"Error listing blobs: {str(e)}"
