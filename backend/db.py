"""Tenant-scoped Supabase access used by the trusted backend."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypeVar
from uuid import UUID

from supabase import Client, create_client

from backend.auth import Principal, TokenClaims
from backend.config import Settings

logger = logging.getLogger(__name__)
T = TypeVar("T")

DEFAULT_AGENT_SETTINGS: dict[str, Any] = {
    "tts_voice": "en-US-AriaNeural",
    "default_region": "",
    "default_resource_group": "",
    "system_prompt": "",
    "disabled_tools": [],
}


class Database:
    """Small repository boundary; every query carries an explicit tenant."""

    def __init__(self, config: Settings):
        self._config = config
        self.client: Client | None = None
        self.available = False
        self._workers = asyncio.Semaphore(16)
        self._background: set[asyncio.Task] = set()

    async def run(self, operation: Callable[[], T]) -> T:
        if not self.client:
            raise RuntimeError("database unavailable")

        async def worker() -> T:
            async with self._workers:
                return await asyncio.to_thread(operation)

        task = asyncio.create_task(worker())
        self._background.add(task)

        def completed(done: asyncio.Task) -> None:
            self._background.discard(done)
            if done.cancelled():
                return
            done.exception()

        task.add_done_callback(completed)
        return await asyncio.shield(task)

    async def connect(self) -> None:
        if not self._config.SUPABASE_URL or not self._config.SUPABASE_SERVICE_ROLE_KEY:
            self.available = False
            return

        client = create_client(
            self._config.SUPABASE_URL,
            self._config.SUPABASE_SERVICE_ROLE_KEY,
        )
        self.client = client
        await asyncio.to_thread(lambda: client.table("tenants").select("id").limit(1).execute())
        self.available = True

    async def ping(self) -> bool:
        if not self.client:
            return False
        try:
            await self.run(lambda: self.client.table("tenants").select("id").limit(1).execute())
            self.available = True
        except Exception:
            self.available = False
        return self.available

    async def resolve_principal(
        self,
        claims: TokenClaims,
        tenant_id: UUID,
    ) -> Principal | None:
        if not self.client:
            return None

        def query():
            return (
                self.client.table("tenant_memberships")
                .select("role,status,tenants!inner(azure_subscription_id,allowed_resource_groups)")
                .eq("tenant_id", str(tenant_id))
                .eq("user_id", str(claims.user_id))
                .eq("status", "active")
                .limit(1)
                .execute()
            )

        result = await self.run(query)
        if not result.data:
            return None
        row = result.data[0]
        tenant = row.get("tenants") or {}
        groups = frozenset(
            group.casefold() for group in (tenant.get("allowed_resource_groups") or [])
        )
        return Principal(
            user_id=claims.user_id,
            tenant_id=tenant_id,
            role=row["role"],
            auth_session_id=claims.auth_session_id,
            expires_at=claims.expires_at,
            azure_subscription_id=tenant.get("azure_subscription_id") or None,
            allowed_resource_groups=groups,
        )

    async def get_settings(self, tenant_id: UUID) -> dict[str, Any]:
        if not self.client:
            return dict(DEFAULT_AGENT_SETTINGS)

        result = await self.run(
            lambda: (
                self.client.table("agent_settings")
                .select("key,value")
                .eq("tenant_id", str(tenant_id))
                .execute()
            )
        )
        output = dict(DEFAULT_AGENT_SETTINGS)
        for row in result.data:
            key, value = row["key"], row["value"]
            if key == "disabled_tools":
                output[key] = value if isinstance(value, list) else []
            elif key in output:
                output[key] = value
        return output

    async def update_settings(self, tenant_id: UUID, values: dict[str, Any]) -> None:
        if not values or not self.client:
            return
        now = datetime.now(UTC).isoformat()
        rows = [
            {
                "tenant_id": str(tenant_id),
                "key": key,
                "value": value,
                "updated_at": now,
            }
            for key, value in values.items()
        ]
        await self.run(
            lambda: (
                self.client.table("agent_settings")
                .upsert(rows, on_conflict="tenant_id,key")
                .execute()
            )
        )

    async def get_tenant(self, tenant_id: UUID) -> dict[str, Any]:
        if not self.client:
            raise RuntimeError("database unavailable")
        result = await self.run(
            lambda: (
                self.client.table("tenants")
                .select("id,name,azure_subscription_id,allowed_resource_groups")
                .eq("id", str(tenant_id))
                .limit(1)
                .execute()
            )
        )
        if not result.data:
            raise LookupError("tenant not found")
        return result.data[0]

    async def log_activity(
        self,
        principal: Principal,
        *,
        connection_id: UUID,
        turn_id: UUID,
        role: str,
        content: str,
        tool_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not self.client:
            return
        row = {
            "tenant_id": str(principal.tenant_id),
            "user_id": str(principal.user_id),
            "connection_id": str(connection_id),
            "turn_id": str(turn_id),
            "role": role,
            "content": content,
            "tool_name": tool_name,
            "metadata": metadata or {},
        }
        try:
            await self.run(lambda: self.client.table("activity_log").insert(row).execute())
        except Exception:
            logger.exception("activity_log_write_failed")

    async def create_azure_operation(
        self,
        principal: Principal,
        *,
        operation_id: UUID,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> None:
        if not self.client:
            raise RuntimeError("database unavailable")
        row = {
            "id": str(operation_id),
            "tenant_id": str(principal.tenant_id),
            "user_id": str(principal.user_id),
            "tool_name": tool_name,
            "arguments": arguments,
            "status": "submitted",
        }
        await self.run(lambda: self.client.table("azure_operations").insert(row).execute())

    async def complete_azure_operation(
        self,
        principal: Principal,
        operation_id: UUID,
        *,
        operation_status: str,
        result: str,
    ) -> None:
        if not self.client:
            raise RuntimeError("database unavailable")
        await self.run(
            lambda: (
                self.client.table("azure_operations")
                .update(
                    {
                        "status": operation_status,
                        "result": result[:32_000],
                        "completed_at": datetime.now(UTC).isoformat(),
                    }
                )
                .eq("tenant_id", str(principal.tenant_id))
                .eq("user_id", str(principal.user_id))
                .eq("id", str(operation_id))
                .execute()
            )
        )
