"""Production FastAPI application for MoodyBlues."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import tempfile
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.agent.graph import ALL_TOOLS, TOOL_PERMISSIONS, agent
from backend.auth import (
    JWTAuthenticator,
    Principal,
    TokenClaims,
    bearer_from_authorization,
    websocket_bearer,
)
from backend.config import Settings, settings
from backend.db import Database
from backend.memory.supabase import SupabaseMemory
from backend.observability import configure_logging, instrument_app
from backend.rag.knowledge import SUPPORTED_EXTENSIONS, KnowledgeBase
from backend.rate_limit import RateLimiter, RateLimitExceeded
from backend.runtime import (
    AgentRuntime,
    AgentSettings,
    ApprovalManager,
    PendingApproval,
    runtime_scope,
)
from backend.tools.azure_common import validate_resource_group_name
from backend.tools.azure_vm import execute_approved_vm_action
from backend.voice.stt import transcribe_audio
from backend.voice.tts import list_voices, stream_speech

logger = logging.getLogger("moodyblues")
bearer_scheme = HTTPBearer(auto_error=False)


class UploadBodyLimitMiddleware:
    """Reject oversized multipart bodies before Starlette spools/parses them."""

    def __init__(self, app, maximum_bytes: int):
        self.app = app
        self.maximum_bytes = maximum_bytes + 1024 * 1024
        self.slots = asyncio.Semaphore(8)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != "/api/knowledge/upload":
            await self.app(scope, receive, send)
            return
        try:
            content_length = int(dict(scope["headers"]).get(b"content-length", b"0"))
        except ValueError:
            content_length = 0
        if content_length > self.maximum_bytes:
            await self._reject(scope, receive, send)
            return

        async with self.slots:
            messages = []
            total = 0
            while True:
                message = await receive()
                messages.append(message)
                if message["type"] == "http.request":
                    total += len(message.get("body", b""))
                    if total > self.maximum_bytes:
                        await self._reject(scope, receive, send)
                        return
                    if not message.get("more_body", False):
                        break
                elif message["type"] == "http.disconnect":
                    return

            async def replay():
                return messages.pop(0) if messages else {"type": "http.disconnect"}

            await self.app(scope, replay, send)

    @staticmethod
    async def _reject(scope, receive, send):
        response = JSONResponse(
            status_code=413,
            content={
                "error": "upload_too_large",
                "message": "Upload exceeds the configured size limit",
            },
        )
        await response(scope, receive, send)


@dataclass(slots=True)
class Services:
    config: Settings
    database: Database = field(init=False)
    limiter: RateLimiter = field(init=False)
    knowledge: KnowledgeBase = field(init=False)
    authenticator: JWTAuthenticator | None = None
    accepting: bool = False
    sockets: set[WebSocket] = field(default_factory=set)
    stt_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(8))
    turn_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(16))
    mutation_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(4))
    background_tasks: set[asyncio.Task] = field(default_factory=set)
    voice_cache: tuple[float, list[dict]] = field(default_factory=lambda: (0.0, []))
    voice_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self):
        self.database = Database(self.config)
        self.limiter = RateLimiter(
            self.config.REDIS_URL,
            fail_closed=self.config.RATE_LIMIT_FAIL_CLOSED,
        )
        self.knowledge = KnowledgeBase(self.database, self.config)

    def track(self, task: asyncio.Task) -> None:
        self.background_tasks.add(task)

        def completed(done: asyncio.Task) -> None:
            self.background_tasks.discard(done)
            with suppress(asyncio.CancelledError):
                if error := done.exception():
                    logger.error("background_task_failed: %s", error)

        task.add_done_callback(completed)


class SettingsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tts_voice: str | None = Field(None, max_length=128, pattern=r"^[A-Za-z0-9-]+$")
    default_region: str | None = Field(None, max_length=128, pattern=r"^[a-z0-9-]*$")
    default_resource_group: str | None = Field(None, max_length=256)
    system_prompt: str | None = Field(None, max_length=8_000)
    disabled_tools: list[str] | None = Field(None, max_length=100)

    @field_validator("disabled_tools")
    @classmethod
    def unique_tools(cls, value: list[str] | None):
        return sorted(set(value)) if value is not None else value

    @field_validator("default_resource_group")
    @classmethod
    def valid_default_resource_group(cls, value: str | None):
        return validate_resource_group_name(value) if value else value


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    approve: bool


def _services(request: Request) -> Services:
    return request.app.state.services


async def current_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    x_tenant_id: Annotated[str | None, Header()] = None,
) -> Principal:
    services = _services(request)
    database_ready = services.database.available or await services.database.ping()
    if not services.authenticator or not database_ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication unavailable")
    authorization = f"{credentials.scheme} {credentials.credentials}" if credentials else None
    token = bearer_from_authorization(authorization)
    claims = await services.authenticator.verify(token)
    try:
        tenant_id = UUID(x_tenant_id) if x_tenant_id else claims.user_id
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid tenant identifier") from None
    principal = await services.database.resolve_principal(claims, tenant_id)
    if not principal:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tenant membership required")
    try:
        await services.limiter.consume(
            "api",
            f"{principal.tenant_id}:{principal.user_id}",
            capacity=120,
            period_seconds=60,
        )
    except RateLimitExceeded as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Rate limit exceeded",
            headers={"Retry-After": str(math.ceil(exc.retry_after))},
        ) from None
    except RuntimeError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Rate-limit service unavailable",
        ) from None
    request.state.principal = principal
    return principal


def permission(name: str):
    async def dependency(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> Principal:
        if not principal.can(name):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permission")
        return principal

    return dependency


def _trim_history(messages: list, config: Settings) -> list:
    candidate = list(messages[-config.MAX_HISTORY_MESSAGES :])
    while candidate and candidate[0].type not in {"human", "user"}:
        candidate.pop(0)
    while (
        candidate
        and sum(len(str(message.content)) for message in candidate) > config.MAX_HISTORY_CHARS
    ):
        candidate.pop(0)
        while candidate and candidate[0].type not in {"human", "user"}:
            candidate.pop(0)
    return candidate


def _message_text(message) -> str:
    return message.content if isinstance(message.content, str) else json.dumps(message.content)


def _approval_event(item: PendingApproval) -> dict[str, Any]:
    return {
        "type": "approval_required",
        "id": str(item.id),
        "tool": item.tool_name,
        "summary": item.summary,
        "expires_at": item.expires_at.isoformat(),
    }


def create_app(config: Settings = settings, supplied_services: Services | None = None) -> FastAPI:
    services = supplied_services or Services(config)
    manage_services = supplied_services is None
    configure_logging(config.LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        errors = config.validation_errors()
        if errors and config.ENVIRONMENT == "production":
            raise RuntimeError("Invalid production configuration: " + "; ".join(errors))
        for error in errors:
            logger.warning("configuration_warning: %s", error)
        if manage_services:
            try:
                await services.database.connect()
            except Exception:
                logger.exception("database_startup_failed")
            try:
                await services.limiter.connect()
            except Exception:
                logger.exception("rate_limiter_startup_failed")
            try:
                services.authenticator = JWTAuthenticator(config)
            except ValueError:
                logger.warning("oidc_authentication_not_configured")
        services.accepting = True
        yield
        services.accepting = False
        sockets = list(services.sockets)
        await asyncio.gather(
            *(socket.close(code=1012, reason="service restart") for socket in sockets),
            return_exceptions=True,
        )
        if services.background_tasks:
            await asyncio.wait(services.background_tasks, timeout=30)
        if manage_services:
            await services.limiter.close()

    app = FastAPI(
        title="MoodyBlues",
        version=config.APP_VERSION,
        docs_url="/api/docs" if config.ENVIRONMENT != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.services = services
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.ALLOWED_HOSTS))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.ALLOWED_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Tenant-ID", "X-Request-ID"],
    )
    app.add_middleware(
        UploadBodyLimitMiddleware,
        maximum_bytes=config.MAX_UPLOAD_BYTES,
    )
    instrument_app(app)

    @app.middleware("http")
    async def request_metadata(request: Request, call_next):
        request_id = request.headers.get("x-request-id", "")
        if len(request_id) > 128 or not request_id:
            request_id = str(uuid4())
        request.state.request_id = request_id
        if request.url.path not in {"/livez", "/readyz", "/api/health"}:
            identity = request.client.host if request.client else "unknown"
            try:
                await services.limiter.consume("ip", identity, capacity=300, period_seconds=60)
            except RateLimitExceeded as exc:
                return JSONResponse(
                    status_code=429,
                    content={"error": "rate_limited", "message": "Rate limit exceeded"},
                    headers={"Retry-After": str(math.ceil(exc.retry_after))},
                )
            except RuntimeError:
                return JSONResponse(
                    status_code=503,
                    content={
                        "error": "dependency_unavailable",
                        "message": "Rate-limit service unavailable",
                    },
                )
        if request.url.path == "/api/knowledge/upload":
            try:
                content_length = int(request.headers.get("content-length", "0"))
            except ValueError:
                content_length = 0
            if content_length > config.MAX_UPLOAD_BYTES + 1024 * 1024:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": "upload_too_large",
                        "message": "Upload exceeds the configured size limit",
                    },
                )
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"connect-src 'self' {config.SUPABASE_URL}; "
            "img-src 'self' data:; media-src 'self' blob:; "
            "script-src 'self'; style-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'"
        )
        if config.ENVIRONMENT == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        logger.info(
            "request method=%s path=%s status=%s duration_ms=%d request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            (time.monotonic() - started) * 1000,
            request_id,
        )
        return response

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, exc: RateLimitExceeded):
        return JSONResponse(
            status_code=429,
            content={"error": "rate_limited", "message": "Rate limit exceeded"},
            headers={"Retry-After": str(math.ceil(exc.retry_after))},
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, _exc: Exception):
        logger.exception(
            "unhandled_request_error request_id=%s",
            getattr(request.state, "request_id", "unknown"),
        )
        return JSONResponse(
            status_code=500,
            content={"error": "internal_error", "message": "The request could not be completed"},
        )

    @app.get("/livez", include_in_schema=False)
    @app.get("/api/health")
    async def live():
        return {
            "status": "ok",
            "version": config.APP_VERSION,
            "build": config.BUILD_SHA,
        }

    @app.get("/readyz", include_in_schema=False)
    async def ready():
        database_ok = await services.database.ping()
        limiter_ok = await services.limiter.ensure_available()
        ready_now = (
            services.accepting and database_ok and services.authenticator is not None and limiter_ok
        )
        return JSONResponse(
            status_code=200 if ready_now else 503,
            content={"status": "ready" if ready_now else "not_ready"},
        )

    @app.get("/api/session")
    async def session(
        principal: Annotated[Principal, Depends(current_principal)],
    ):
        return {
            "user_id": str(principal.user_id),
            "tenant_id": str(principal.tenant_id),
            "role": principal.role,
            "permissions": sorted(principal.permissions),
        }

    @app.get("/api/tenant")
    async def tenant(
        principal: Annotated[Principal, Depends(permission("settings.read"))],
    ):
        return await services.database.get_tenant(principal.tenant_id)

    @app.get("/api/voices")
    async def voices(
        _principal: Annotated[Principal, Depends(permission("settings.read"))],
    ):
        async with services.voice_lock:
            cached_at, cached = services.voice_cache
            if not cached or time.monotonic() - cached_at > 3_600:
                cached = await asyncio.wait_for(list_voices("en"), timeout=15)
                services.voice_cache = (time.monotonic(), cached)
        return {"voices": cached}

    @app.get("/api/tools")
    async def tools(
        principal: Annotated[Principal, Depends(permission("settings.read"))],
    ):
        tenant_settings = await services.database.get_settings(principal.tenant_id)
        disabled = set(tenant_settings["disabled_tools"])
        return {
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "enabled": tool.name not in disabled,
                }
                for tool in ALL_TOOLS
                if principal.can(TOOL_PERMISSIONS[tool.name])
            ]
        }

    @app.get("/api/settings")
    async def get_settings(
        principal: Annotated[Principal, Depends(permission("settings.read"))],
    ):
        return await services.database.get_settings(principal.tenant_id)

    @app.put("/api/settings")
    async def update_settings(
        payload: SettingsPayload,
        principal: Annotated[Principal, Depends(permission("settings.write"))],
    ):
        values = payload.model_dump(exclude_unset=True, exclude_none=True)
        unknown = set(values.get("disabled_tools", [])) - {tool.name for tool in ALL_TOOLS}
        if unknown:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown tool name")
        await services.database.update_settings(principal.tenant_id, values)
        return await services.database.get_settings(principal.tenant_id)

    @app.get("/api/knowledge")
    async def knowledge(
        principal: Annotated[Principal, Depends(permission("knowledge.read"))],
    ):
        return await services.knowledge.get_stats(principal.tenant_id)

    @app.post("/api/knowledge/upload", status_code=201)
    async def upload_knowledge(
        principal: Annotated[Principal, Depends(permission("knowledge.write"))],
        file: UploadFile = File(...),
    ):
        try:
            await services.limiter.consume(
                "upload",
                f"{principal.tenant_id}:{principal.user_id}",
                capacity=10,
                period_seconds=3_600,
            )
        except RuntimeError:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Rate-limit service unavailable",
            ) from None
        display_name = Path((file.filename or "").replace("\\", "/")).name[:255]
        extension = Path(display_name).suffix.lower()
        if not display_name or extension not in SUPPORTED_EXTENSIONS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsupported file type")

        path: Path | None = None
        total = 0
        first_bytes = b""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temporary:
                path = Path(temporary.name)
                while chunk := await file.read(64 * 1024):
                    total += len(chunk)
                    if total > config.MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            status.HTTP_413_CONTENT_TOO_LARGE,
                            "Upload exceeds the configured size limit",
                        )
                    if not first_bytes:
                        first_bytes = chunk[:8]
                    temporary.write(chunk)
            if total == 0:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Uploaded file is empty")
            if extension == ".pdf" and not first_bytes.startswith(b"%PDF-"):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid PDF signature")
            async with asyncio.timeout(180):
                document_id = await services.knowledge.upload_document(
                    principal.tenant_id, path, display_name
                )
            return {
                "doc_id": str(document_id),
                "filename": display_name,
                "size_bytes": total,
            }
        except TimeoutError:
            raise HTTPException(
                status.HTTP_504_GATEWAY_TIMEOUT,
                "Document indexing timed out",
            ) from None
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
        finally:
            await file.close()
            if path:
                with suppress(OSError):
                    os.unlink(path)

    @app.delete("/api/knowledge/{document_id}")
    async def delete_knowledge(
        document_id: UUID,
        principal: Annotated[Principal, Depends(permission("knowledge.write"))],
    ):
        deleted = await services.knowledge.delete_document(principal.tenant_id, document_id)
        if not deleted:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
        return {"message": "Document deleted"}

    @app.get("/api/conversations")
    async def conversations(
        principal: Annotated[Principal, Depends(current_principal)],
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=200),
        search: str | None = Query(None, max_length=200),
    ):
        if not (principal.can("logs.read.own") or principal.can("logs.read.all")):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permission")
        client = services.database.client
        if not client:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable")
        offset = (page - 1) * page_size
        turns = await services.database.run(
            lambda: client.rpc(
                "list_activity_turns",
                {
                    "target_tenant_id": str(principal.tenant_id),
                    "requesting_user_id": str(principal.user_id),
                    "include_all_users": principal.can("logs.read.all"),
                    "search_query": search or None,
                    "page_offset": offset,
                    "page_count": page_size,
                },
            ).execute()
        )
        turn_ids = [row["turn_id"] for row in turns.data]
        total = int(turns.data[0]["total_count"]) if turns.data else 0
        if turn_ids:
            result = await services.database.run(
                lambda: (
                    client.table("activity_log")
                    .select(
                        "id,user_id,connection_id,turn_id,role,content,tool_name,"
                        "metadata,created_at"
                    )
                    .eq("tenant_id", str(principal.tenant_id))
                    .in_("turn_id", turn_ids)
                    .order("created_at", desc=True)
                    .execute()
                )
            )
            rows = result.data
        else:
            rows = []
        return {
            "conversations": rows,
            "has_more": offset + page_size < total,
            "total": total,
            "page": page,
        }

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await _handle_websocket(websocket, services)

    app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
    if config.FRONTEND_DIST_DIR.is_dir():
        assets = config.FRONTEND_DIST_DIR / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "ws", "static/")):
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        index = config.FRONTEND_DIST_DIR / "index.html"
        if index.is_file():
            return FileResponse(index)
        if not path:
            return JSONResponse(
                status_code=503,
                content={"error": "frontend_unavailable", "message": "Frontend is not built"},
            )
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    return app


async def _websocket_identity(
    websocket: WebSocket,
    services: Services,
) -> tuple[TokenClaims, Principal, str | None]:
    identity = websocket.client.host if websocket.client else "unknown"
    await services.limiter.consume("websocket-ip", identity, capacity=30, period_seconds=60)
    origin = websocket.headers.get("origin")
    if origin and origin not in services.config.ALLOWED_ORIGINS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origin not allowed")
    if (
        services.config.ENVIRONMENT == "production"
        and not origin
        and not websocket.headers.get("authorization")
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origin required")
    database_ready = services.database.available or await services.database.ping()
    if not services.authenticator or not database_ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication unavailable")
    token, selected_protocol = websocket_bearer(websocket)
    claims = await services.authenticator.verify(token)
    try:
        tenant_id = UUID(websocket.query_params.get("tenant_id", str(claims.user_id)))
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid tenant identifier") from None
    principal = await services.database.resolve_principal(claims, tenant_id)
    if not principal or not principal.can("chat.use"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tenant chat access required")
    await services.limiter.consume(
        "websocket-connect",
        f"{tenant_id}:{claims.user_id}",
        capacity=10,
        period_seconds=60,
    )
    reflected_protocol = (
        selected_protocol if websocket.headers.get("sec-websocket-protocol") else None
    )
    return claims, principal, reflected_protocol


async def _handle_websocket(websocket: WebSocket, services: Services) -> None:
    if not services.accepting:
        await websocket.close(code=1013)
        return
    try:
        claims, principal, protocol = await _websocket_identity(websocket, services)
    except HTTPException as exc:
        await websocket.close(code=4403 if exc.status_code == 403 else 4401)
        return
    except (RateLimitExceeded, RuntimeError):
        await websocket.close(code=4429)
        return

    connection_id = uuid4()
    lease_identity = f"{principal.tenant_id}:{principal.user_id}"
    try:
        await services.limiter.acquire(
            "websocket",
            lease_identity,
            str(connection_id),
            limit=2,
        )
    except (RateLimitExceeded, RuntimeError):
        await websocket.close(code=4429)
        return

    await websocket.accept(subprotocol=protocol)
    services.sockets.add(websocket)
    send_lock = asyncio.Lock()
    audio_buffer = bytearray()
    discarding_audio = False
    history: list = []
    approvals = ApprovalManager(principal, services.config.APPROVAL_TTL_SECONDS)
    memory = SupabaseMemory(services.database, principal)
    active_task: asyncio.Task | None = None
    active_runtime: AgentRuntime | None = None
    active_turn_id: UUID | None = None
    connection_mutations: set[asyncio.Task] = set()

    async def send_json(payload: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    async def send_bytes(payload: bytes) -> None:
        async with send_lock:
            await websocket.send_bytes(payload)

    try:
        await memory.initialize()
        preferences = await memory.get_all_preferences()
        history.extend(
            await memory.get_recent_conversations(limit=services.config.MAX_HISTORY_MESSAGES)
        )
        session_context = memory.format_preferences_for_prompt(preferences)
    except Exception:
        logger.exception("memory_initialization_failed")
        session_context = ""

    async def refresh_principal() -> Principal:
        nonlocal principal
        if claims.expires_at <= datetime.now(UTC):
            raise PermissionError("access token expired")
        refreshed = await services.database.resolve_principal(claims, principal.tenant_id)
        if not refreshed or not refreshed.can("chat.use"):
            raise PermissionError("tenant membership revoked")
        principal = refreshed
        return refreshed

    async def speak(text: str, runtime: AgentRuntime, turn_id: UUID) -> None:
        if not text or runtime.cancellation.is_set():
            return
        await send_json({"type": "audio_start", "turn_id": str(turn_id), "mime": "audio/mpeg"})
        total = 0
        try:
            async with asyncio.timeout(60):
                async for chunk in stream_speech(text[:4_000], runtime.settings.tts_voice):
                    if runtime.cancellation.is_set():
                        raise asyncio.CancelledError
                    total += len(chunk)
                    if total > 10 * 1024 * 1024:
                        raise RuntimeError("TTS output exceeded limit")
                    await send_bytes(chunk)
            await send_json({"type": "audio_end", "turn_id": str(turn_id)})
        except asyncio.CancelledError:
            await send_json({"type": "audio_cancel", "turn_id": str(turn_id)})
            raise
        except Exception:
            logger.exception("tts_failed turn_id=%s", turn_id)
            await send_json({"type": "audio_cancel", "turn_id": str(turn_id)})

    async def log(
        runtime: AgentRuntime,
        turn_id: UUID,
        role: str,
        content: str,
        tool_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        await services.database.log_activity(
            runtime.principal,
            connection_id=connection_id,
            turn_id=turn_id,
            role=role,
            content=content[:32_000],
            tool_name=tool_name,
            metadata=metadata,
        )

    async def process_text(text: str, turn_id: UUID) -> None:
        nonlocal history, active_runtime
        text = text.strip()
        if not text or len(text) > services.config.MAX_TEXT_CHARS:
            await send_json(
                {"type": "error", "code": "invalid_text", "message": "Invalid text length"}
            )
            return
        try:
            current = await refresh_principal()
            await services.limiter.consume(
                "agent-turn",
                f"{current.tenant_id}:{current.user_id}",
                capacity=20,
                period_seconds=60,
            )
        except RateLimitExceeded as exc:
            await send_json(
                {
                    "type": "error",
                    "code": "rate_limited",
                    "message": "Too many requests",
                    "retry_after": exc.retry_after,
                }
            )
            return
        except PermissionError:
            code = 4401 if claims.expires_at <= datetime.now(UTC) else 4403
            await websocket.close(code=code)
            return
        try:
            snapshot = AgentSettings.from_dict(
                await services.database.get_settings(current.tenant_id)
            )
        except Exception:
            logger.exception("settings_snapshot_failed turn_id=%s", turn_id)
            await send_json(
                {
                    "type": "error",
                    "code": "dependency_unavailable",
                    "message": "Settings are temporarily unavailable",
                }
            )
            return
        runtime = AgentRuntime(
            principal=current,
            settings=snapshot,
            approvals=approvals,
            memory=memory,
            knowledge=services.knowledge,
            session_context=session_context,
        )
        active_runtime = runtime
        before_approval = approvals.latest()
        await send_json({"type": "status", "status": "processing", "turn_id": str(turn_id)})
        await log(runtime, turn_id, "user", text)
        input_messages = _trim_history([*history, HumanMessage(content=text)], services.config)
        input_count = len(input_messages)
        try:

            async def invoke_agent():
                async with services.turn_slots:
                    with runtime_scope(runtime):
                        async with asyncio.timeout(services.config.TURN_TIMEOUT_SECONDS):
                            return await agent.ainvoke(
                                {"messages": input_messages},
                                config={"recursion_limit": 20},
                            )

            worker = asyncio.create_task(invoke_agent())
            services.track(worker)
            result = await asyncio.shield(worker)
            if runtime.cancellation.is_set():
                raise asyncio.CancelledError
            output_messages = result["messages"]
            new_messages = output_messages[input_count:]
            tool_arguments: dict[str, dict] = {}
            for message in new_messages:
                if isinstance(message, AIMessage):
                    for call in message.tool_calls:
                        tool_arguments[call["id"]] = {
                            "name": call["name"],
                            "args": call["args"],
                        }
            for message in new_messages:
                if message.type == "tool":
                    call = tool_arguments.get(getattr(message, "tool_call_id", ""), {})
                    await log(
                        runtime,
                        turn_id,
                        "tool",
                        _message_text(message),
                        getattr(message, "name", None),
                        {"arguments": call.get("args", {})},
                    )
            response = next(
                (
                    _message_text(message)
                    for message in reversed(new_messages)
                    if message.type == "ai"
                    and message.content
                    and not getattr(message, "tool_calls", None)
                ),
                "",
            )
            history = _trim_history(output_messages, services.config)
            if response:
                await memory.add_turn(text, response)
                await log(runtime, turn_id, "assistant", response)
                await send_json({"type": "response", "text": response, "turn_id": str(turn_id)})
            pending = approvals.latest()
            if pending and (not before_approval or pending.id != before_approval.id):
                await send_json(_approval_event(pending))
                await log(
                    runtime,
                    turn_id,
                    "system",
                    pending.summary,
                    pending.tool_name,
                    {"approval_id": str(pending.id), "status": "pending"},
                )
            if response:
                await send_json({"type": "status", "status": "speaking", "turn_id": str(turn_id)})
                await speak(response, runtime, turn_id)
        except asyncio.CancelledError:
            runtime.cancellation.set()
            raise
        except TimeoutError:
            runtime.cancellation.set()
            await send_json(
                {"type": "error", "code": "turn_timeout", "message": "The turn timed out"}
            )
        except RateLimitExceeded as exc:
            await send_json(
                {
                    "type": "error",
                    "code": "rate_limited",
                    "message": "Too many requests",
                    "retry_after": exc.retry_after,
                }
            )
        except PermissionError:
            code = 4401 if claims.expires_at <= datetime.now(UTC) else 4403
            await websocket.close(code=code)
        except Exception:
            logger.exception("agent_turn_failed turn_id=%s", turn_id)
            await send_json(
                {
                    "type": "error",
                    "code": "agent_error",
                    "message": "The request could not be completed",
                }
            )
        finally:
            if not runtime.cancellation.is_set():
                await send_json({"type": "status", "status": "listening", "turn_id": str(turn_id)})

    async def process_audio(audio: bytes, turn_id: UUID) -> None:
        await send_json({"type": "status", "status": "processing", "turn_id": str(turn_id)})
        try:
            current = await refresh_principal()
            identity = f"{current.tenant_id}:{current.user_id}"
            await services.limiter.consume("stt-request", identity, capacity=30, period_seconds=60)
            await services.limiter.consume(
                "stt-duration",
                identity,
                capacity=120,
                period_seconds=60,
                cost=max(1, math.ceil(len(audio) / 32_000)),
            )

            async def transcribe():
                async with services.stt_slots:
                    return await asyncio.to_thread(transcribe_audio, audio)

            worker = asyncio.create_task(transcribe())
            services.track(worker)
            transcript = await asyncio.wait_for(asyncio.shield(worker), timeout=30)
            if not transcript:
                return
            await send_json({"type": "transcript", "text": transcript, "turn_id": str(turn_id)})
            await process_text(transcript, turn_id)
        except asyncio.CancelledError:
            raise
        except RateLimitExceeded as exc:
            await send_json(
                {
                    "type": "error",
                    "code": "rate_limited",
                    "message": "Speech quota exceeded",
                    "retry_after": exc.retry_after,
                }
            )
        except PermissionError:
            code = 4401 if claims.expires_at <= datetime.now(UTC) else 4403
            await websocket.close(code=code)
        except Exception:
            logger.exception("stt_failed turn_id=%s", turn_id)
            await send_json(
                {
                    "type": "error",
                    "code": "transcription_failed",
                    "message": "Transcription failed",
                }
            )
        finally:
            if websocket in services.sockets:
                with suppress(Exception):
                    await send_json(
                        {
                            "type": "status",
                            "status": "listening",
                            "turn_id": str(turn_id),
                        }
                    )

    async def execute_approval(decision: ApprovalDecision, turn_id: UUID) -> None:
        try:
            current = await refresh_principal()
            if not current.can("azure.mutate"):
                raise PermissionError("mutation permission revoked")
            item, grant = approvals.decide(decision.id, decision.approve)
        except (PermissionError, ValueError):
            await send_json(
                {
                    "type": "approval_result",
                    "id": str(decision.id),
                    "status": "expired",
                    "turn_id": str(turn_id),
                }
            )
            return
        snapshot = AgentSettings.from_dict(await services.database.get_settings(current.tenant_id))
        runtime = AgentRuntime(
            principal=current,
            settings=snapshot,
            approvals=approvals,
            memory=memory,
            knowledge=services.knowledge,
            session_context=session_context,
        )
        if grant is None:
            await send_json(
                {
                    "type": "approval_result",
                    "id": str(item.id),
                    "status": "rejected",
                    "turn_id": str(turn_id),
                }
            )
            await log(
                runtime,
                turn_id,
                "system",
                item.summary,
                item.tool_name,
                {"approval_id": str(item.id), "status": "rejected"},
            )
            return

        arguments = dict(item.arguments)
        try:
            await services.database.create_azure_operation(
                current,
                operation_id=item.id,
                tool_name=item.tool_name,
                arguments=arguments,
            )
        except Exception:
            logger.exception("azure_operation_ledger_failed approval_id=%s", item.id)
            with suppress(Exception):
                await send_json(
                    {
                        "type": "approval_result",
                        "id": str(item.id),
                        "status": "failed",
                        "message": "The operation ledger is unavailable; nothing was executed.",
                        "turn_id": str(turn_id),
                    }
                )
                await send_json(
                    {
                        "type": "error",
                        "code": "operation_ledger_unavailable",
                        "message": "The operation ledger is unavailable; nothing was executed.",
                    }
                )
            return

        await log(
            runtime,
            turn_id,
            "system",
            item.summary,
            item.tool_name,
            {
                "approval_id": str(item.id),
                "status": "submitted",
                "arguments": arguments,
            },
        )
        with suppress(Exception):
            await send_json({"type": "status", "status": "processing", "turn_id": str(turn_id)})

        operation_status = "unknown"
        result = "Azure operation outcome is unknown; do not retry automatically."
        try:
            async with services.mutation_slots:
                latest = await services.database.resolve_principal(claims, current.tenant_id)
                if not latest or not latest.can("azure.mutate"):
                    operation_status = "cancelled"
                    result = "Azure permission was revoked before execution."
                else:
                    runtime.principal = latest
                    with runtime_scope(runtime):
                        operation_status, result = await asyncio.to_thread(
                            execute_approved_vm_action,
                            item.tool_name,
                            arguments,
                            grant,
                        )
        except PermissionError:
            operation_status = "cancelled"
            result = "Azure entitlement changed after approval; nothing was executed."
        except Exception:
            logger.exception("azure_operation_failed approval_id=%s", item.id)
        finally:
            try:
                await services.database.complete_azure_operation(
                    current,
                    item.id,
                    operation_status=operation_status,
                    result=result,
                )
            except Exception:
                logger.exception("azure_operation_completion_log_failed approval_id=%s", item.id)
            await log(
                runtime,
                turn_id,
                "tool",
                result,
                item.tool_name,
                {
                    "approval_id": str(item.id),
                    "status": operation_status,
                    "arguments": arguments,
                },
            )

        if websocket in services.sockets:
            with suppress(Exception):
                await send_json(
                    {
                        "type": "approval_result",
                        "id": str(item.id),
                        "status": operation_status,
                        "message": result,
                        "turn_id": str(turn_id),
                    }
                )
                await send_json({"type": "response", "text": result, "turn_id": str(turn_id)})
                await speak(result, runtime, turn_id)
                await send_json({"type": "status", "status": "listening", "turn_id": str(turn_id)})

    async def cancel_active(reason: str) -> None:
        nonlocal active_task, active_runtime, active_turn_id
        cancelled_turn_id = active_turn_id
        if active_runtime:
            active_runtime.cancellation.set()
        cancelled_approvals = approvals.clear() if reason != "approval" else []
        if active_task and not active_task.done():
            active_task.cancel()
            with suppress(asyncio.CancelledError, TimeoutError):
                await asyncio.wait_for(active_task, timeout=1)
        if cancelled_turn_id:
            with suppress(Exception):
                await send_json(
                    {
                        "type": "audio_cancel",
                        "turn_id": str(cancelled_turn_id),
                        "reason": reason,
                    }
                )
        for approval in cancelled_approvals:
            with suppress(Exception):
                await send_json(
                    {
                        "type": "approval_result",
                        "id": str(approval.id),
                        "status": "cancelled",
                    }
                )
        active_task = None
        active_runtime = None
        active_turn_id = None

    async def launch(coroutine, turn_id: UUID) -> None:
        nonlocal active_task, active_runtime, active_turn_id
        await cancel_active("superseded")
        active_turn_id = turn_id
        active_task = asyncio.create_task(coroutine)

        def consume_result(task: asyncio.Task):
            nonlocal active_task, active_runtime, active_turn_id
            with suppress(asyncio.CancelledError):
                exception = task.exception()
                if exception:
                    logger.error("websocket_task_failed: %s", exception)
            if active_task is task:
                active_task = None
                active_runtime = None
                active_turn_id = None

        active_task.add_done_callback(consume_result)

    try:
        await send_json({"type": "status", "status": "listening"})
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                incoming = message["bytes"]
                if not incoming:
                    continue
                if discarding_audio:
                    continue
                if len(incoming) > services.config.MAX_AUDIO_FRAME_BYTES or len(incoming) % 2:
                    audio_buffer.clear()
                    await send_json(
                        {
                            "type": "error",
                            "code": "invalid_audio_frame",
                            "message": "Invalid audio frame",
                        }
                    )
                    continue
                if len(audio_buffer) + len(incoming) > services.config.MAX_AUDIO_BYTES:
                    audio_buffer.clear()
                    discarding_audio = True
                    await send_json(
                        {
                            "type": "error",
                            "code": "audio_too_long",
                            "message": "Audio exceeded the 30 second limit",
                        }
                    )
                    continue
                audio_buffer.extend(incoming)
                continue

            raw = message.get("text") or ""
            if not raw or len(raw) > services.config.MAX_TEXT_CHARS + 1_024:
                await send_json(
                    {"type": "error", "code": "invalid_message", "message": "Invalid message"}
                )
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await send_json(
                    {"type": "error", "code": "invalid_json", "message": "Invalid JSON"}
                )
                continue
            message_type = data.get("type")
            try:
                await services.limiter.consume(
                    "websocket-message",
                    lease_identity,
                    capacity=120,
                    period_seconds=60,
                )
            except (RateLimitExceeded, RuntimeError):
                await websocket.close(code=4429)
                break
            if message_type == "text":
                turn_id = uuid4()
                await launch(process_text(str(data.get("text", "")), turn_id), turn_id)
            elif message_type in {"interrupt", "speech_start"}:
                await cancel_active("interrupted")
                if message_type == "speech_start":
                    audio_buffer.clear()
                    discarding_audio = False
                await send_json(
                    {
                        "type": "status",
                        "status": "recording" if message_type == "speech_start" else "listening",
                    }
                )
            elif message_type == "audio_end":
                if discarding_audio:
                    audio_buffer.clear()
                    discarding_audio = False
                    await send_json({"type": "status", "status": "listening"})
                    continue
                audio = bytes(audio_buffer)
                audio_buffer.clear()
                if audio:
                    turn_id = uuid4()
                    await launch(process_audio(audio, turn_id), turn_id)
            elif message_type == "discard_audio":
                audio_buffer.clear()
                discarding_audio = False
            elif message_type == "ping":
                try:
                    await services.limiter.acquire(
                        "websocket",
                        lease_identity,
                        str(connection_id),
                        limit=2,
                    )
                    await send_json({"type": "pong"})
                except (RateLimitExceeded, RuntimeError):
                    await websocket.close(code=4429)
                    break
            elif message_type == "clear":
                await cancel_active("cleared")
                try:
                    current = await refresh_principal()
                    await services.limiter.consume(
                        "clear-history",
                        f"{current.tenant_id}:{current.user_id}",
                        capacity=10,
                        period_seconds=60,
                    )
                except (PermissionError, RateLimitExceeded, RuntimeError):
                    await websocket.close(code=4403)
                    break
                history.clear()
                await memory.clear_conversations()
                await send_json({"type": "cleared"})
                await send_json({"type": "status", "status": "listening"})
            elif message_type == "approval_decision":
                try:
                    decision = ApprovalDecision.model_validate(
                        {"id": data.get("id"), "approve": data.get("approve")}
                    )
                except ValueError:
                    await send_json(
                        {
                            "type": "error",
                            "code": "invalid_approval",
                            "message": "Invalid approval decision",
                        }
                    )
                    continue
                pending = approvals.latest()
                if not pending or pending.id != decision.id:
                    await send_json(
                        {
                            "type": "approval_result",
                            "id": str(decision.id),
                            "status": "expired",
                        }
                    )
                    continue
                if connection_mutations or len(services.background_tasks) >= 64:
                    approvals.clear()
                    await send_json(
                        {
                            "type": "approval_result",
                            "id": str(decision.id),
                            "status": "busy",
                            "message": "Mutation capacity is currently full.",
                        }
                    )
                    continue
                turn_id = uuid4()
                await cancel_active("approval")
                mutation_task = asyncio.create_task(execute_approval(decision, turn_id))
                connection_mutations.add(mutation_task)
                mutation_task.add_done_callback(connection_mutations.discard)
                services.track(mutation_task)
            else:
                await send_json(
                    {
                        "type": "error",
                        "code": "unsupported_message",
                        "message": "Unsupported message type",
                    }
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("websocket_failed connection_id=%s", connection_id)
    finally:
        await cancel_active("disconnected")
        services.sockets.discard(websocket)
        await services.limiter.release("websocket", lease_identity, str(connection_id))


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.ENVIRONMENT == "development",
        ws_max_size=settings.MAX_AUDIO_FRAME_BYTES + 1_024,
        timeout_graceful_shutdown=30,
    )
