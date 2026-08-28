"""Request-scoped agent state and one-time mutation approvals."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

from backend.auth import Principal


@dataclass(frozen=True, slots=True)
class AgentSettings:
    tts_voice: str
    default_region: str
    default_resource_group: str
    system_prompt: str
    disabled_tools: frozenset[str]

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> AgentSettings:
        return cls(
            tts_voice=str(values.get("tts_voice") or "en-US-AriaNeural")[:128],
            default_region=str(values.get("default_region") or "")[:128],
            default_resource_group=str(values.get("default_resource_group") or "")[:256],
            system_prompt=str(values.get("system_prompt") or "")[:8_000],
            disabled_tools=frozenset(str(name) for name in (values.get("disabled_tools") or [])),
        )


@dataclass(frozen=True, slots=True)
class PendingApproval:
    id: UUID
    tool_name: str
    arguments: Mapping[str, Any]
    fingerprint: str
    summary: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ApprovalGrant:
    approval_id: UUID
    tool_name: str
    fingerprint: str
    user_id: UUID
    tenant_id: UUID


class ApprovalManager:
    """Connection-local, fail-closed approval capability store."""

    def __init__(self, principal: Principal, ttl_seconds: int):
        self._principal = principal
        self._ttl = ttl_seconds
        self._pending: dict[UUID, PendingApproval] = {}
        self._lock = threading.Lock()

    @staticmethod
    def fingerprint(tool_name: str, arguments: Mapping[str, Any]) -> str:
        canonical = json.dumps(
            {"tool": tool_name, "arguments": arguments},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()

    def request(
        self,
        tool_name: str,
        arguments: Mapping[str, Any],
        summary: str,
    ) -> PendingApproval:
        self._principal.require("azure.mutate")
        now = datetime.now(UTC)
        fingerprint = self.fingerprint(tool_name, arguments)
        with self._lock:
            self._pending = {
                approval_id: item
                for approval_id, item in self._pending.items()
                if item.expires_at > now
            }
            for item in self._pending.values():
                if item.fingerprint == fingerprint:
                    return item
            if self._pending:
                raise ValueError("Resolve the existing approval before requesting another.")
            item = PendingApproval(
                id=uuid4(),
                tool_name=tool_name,
                arguments=MappingProxyType(dict(arguments)),
                fingerprint=fingerprint,
                summary=summary,
                expires_at=now + timedelta(seconds=self._ttl),
            )
            self._pending[item.id] = item
            return item

    def decide(
        self, approval_id: UUID, approve: bool
    ) -> tuple[PendingApproval, ApprovalGrant | None]:
        with self._lock:
            item = self._pending.pop(approval_id, None)
        if not item or item.expires_at <= datetime.now(UTC):
            raise ValueError("approval is missing or expired")
        if not approve:
            return item, None
        self._principal.require("azure.mutate")
        return item, ApprovalGrant(
            approval_id=item.id,
            tool_name=item.tool_name,
            fingerprint=item.fingerprint,
            user_id=self._principal.user_id,
            tenant_id=self._principal.tenant_id,
        )

    def latest(self) -> PendingApproval | None:
        now = datetime.now(UTC)
        with self._lock:
            live = [item for item in self._pending.values() if item.expires_at > now]
        return max(live, key=lambda item: item.expires_at) if live else None

    def clear(self) -> list[PendingApproval]:
        with self._lock:
            items = list(self._pending.values())
            self._pending.clear()
        return items


@dataclass(slots=True)
class AgentRuntime:
    principal: Principal
    settings: AgentSettings
    approvals: ApprovalManager
    memory: Any | None = None
    knowledge: Any | None = None
    session_context: str = ""
    cancellation: threading.Event = field(default_factory=threading.Event)

    def require(self, permission: str) -> None:
        self.principal.require(permission)
        if self.cancellation.is_set():
            raise RuntimeError("turn cancelled")


_runtime: ContextVar[AgentRuntime | None] = ContextVar("agent_runtime", default=None)


def get_runtime() -> AgentRuntime:
    runtime = _runtime.get()
    if runtime is None:
        raise RuntimeError("agent runtime is not available")
    return runtime


@contextmanager
def runtime_scope(runtime: AgentRuntime) -> Iterator[AgentRuntime]:
    token = _runtime.set(runtime)
    try:
        yield runtime
    finally:
        _runtime.reset(token)


def validate_grant(
    grant: ApprovalGrant,
    tool_name: str,
    arguments: Mapping[str, Any],
) -> AgentRuntime:
    runtime = get_runtime()
    runtime.require("azure.mutate")
    if (
        grant.user_id != runtime.principal.user_id
        or grant.tenant_id != runtime.principal.tenant_id
        or grant.tool_name != tool_name
        or grant.fingerprint != ApprovalManager.fingerprint(tool_name, arguments)
    ):
        raise PermissionError("invalid approval grant")
    return runtime
