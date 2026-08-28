"""OIDC authentication and application authorization primitives."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import jwt
from fastapi import HTTPException, WebSocket, status
from jwt import PyJWKClient
from jwt.exceptions import (
    InvalidTokenError,
    PyJWKClientConnectionError,
    PyJWKClientError,
)

from backend.config import Settings

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "viewer": frozenset(
        {
            "chat.use",
            "azure.read",
            "settings.read",
            "knowledge.read",
            "logs.read.own",
            "preferences.write",
        }
    ),
    "operator": frozenset(
        {
            "chat.use",
            "azure.read",
            "azure.mutate",
            "settings.read",
            "knowledge.read",
            "knowledge.write",
            "logs.read.own",
            "preferences.write",
        }
    ),
    "admin": frozenset(
        {
            "chat.use",
            "azure.read",
            "azure.mutate",
            "settings.read",
            "settings.write",
            "knowledge.read",
            "knowledge.write",
            "logs.read.all",
            "preferences.write",
            "members.manage",
        }
    ),
    "owner": frozenset({"*"}),
}


@dataclass(frozen=True, slots=True)
class TokenClaims:
    user_id: UUID
    auth_session_id: str
    expires_at: datetime
    raw_token: str


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    tenant_id: UUID
    role: str
    auth_session_id: str
    expires_at: datetime
    azure_subscription_id: str | None = None
    allowed_resource_groups: frozenset[str] = frozenset()

    @property
    def permissions(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, frozenset())

    def can(self, permission: str) -> bool:
        return "*" in self.permissions or permission in self.permissions

    def require(self, permission: str) -> None:
        if not self.can(permission):
            raise PermissionError(f"permission required: {permission}")

    def allows_resource_group(self, resource_group: str) -> bool:
        normalized = resource_group.casefold()
        return "*" in self.allowed_resource_groups or normalized in self.allowed_resource_groups


class JWTAuthenticator:
    """Locally validates short-lived asymmetric OIDC access tokens."""

    def __init__(self, config: Settings):
        if not config.jwks_url or not config.issuer:
            raise ValueError("OIDC issuer and JWKS URL must be configured")
        self._issuer = config.issuer
        self._audience = config.OIDC_AUDIENCE
        self._algorithms = config.OIDC_ALGORITHMS
        self._jwks = PyJWKClient(config.jwks_url, cache_keys=True, lifespan=300)

    def _verify_sync(self, token: str) -> TokenClaims:
        signing_key = self._jwks.get_signing_key_from_jwt(token)
        payload: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=list(self._algorithms),
            audience=self._audience,
            issuer=self._issuer,
            leeway=30,
            options={"require": ["exp", "iat", "sub"]},
        )
        user_id = UUID(payload["sub"])
        expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        session_id = str(payload.get("session_id") or payload.get("sid") or payload["sub"])
        return TokenClaims(user_id, session_id, expires_at, token)

    async def verify(self, token: str) -> TokenClaims:
        if not token or len(token) > 16_384:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid bearer token")
        try:
            return await asyncio.to_thread(self._verify_sync, token)
        except PyJWKClientConnectionError:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Identity provider temporarily unavailable",
            ) from None
        except (InvalidTokenError, PyJWKClientError, ValueError, TypeError):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Invalid or expired bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from None


def bearer_from_authorization(value: str | None) -> str:
    if not value:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Bearer authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = value.partition(" ")
    if scheme.casefold() != "bearer" or not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid authorization header")
    return token


def websocket_bearer(websocket: WebSocket) -> tuple[str, str]:
    """Read a JWT from ``Sec-WebSocket-Protocol: bearer, <JWT>``.

    Browsers cannot set Authorization headers. The server selects only the
    constant ``bearer`` protocol, so the JWT is not reflected in the response.
    """

    authorization = websocket.headers.get("authorization")
    if authorization:
        return bearer_from_authorization(authorization), "bearer"

    protocols = [
        item.strip() for item in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    if len(protocols) != 2 or protocols[0].casefold() != "bearer" or not protocols[1]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "WebSocket authentication required")
    return protocols[1], "bearer"
