# MoodyBlues

Secure, tenant-aware voice operations for Azure. MoodyBlues combines a React dashboard,
FastAPI, LangGraph/Groq, Deepgram speech-to-text, edge-tts, the Azure SDK, Supabase Auth,
PostgreSQL memory, and pgvector-backed document search.

## Security model

- Supabase/OIDC access tokens authenticate every API and WebSocket operation.
- Database membership, not JWT user metadata, determines tenant and role.
- `viewer`, `operator`, `admin`, and `owner` roles are enforced server-side.
- Each tenant is mapped to an Azure subscription and explicit resource-group allowlist.
- VM start/stop requests create short-lived, one-time approvals. Only the structured
  Approve button can execute the server-stored arguments; conversational "yes" cannot.
- Retrieved documents and cloud metadata are treated as untrusted prompt data.
- Redis-backed token buckets protect HTTP, WebSocket, agent, and upload workloads.
- Supabase RLS provides a second tenant boundary behind explicit backend filters.

The backend should run with a least-privilege Azure managed/workload identity. Grant only
the roles and subscriptions required by each configured tenant.

## Architecture

```text
Browser (Supabase Auth + React + AudioWorklet)
  ├── Bearer REST ────────────────┐
  └── authenticated WebSocket ────┤
                                  ▼
FastAPI ── LangGraph/Groq ── guarded Azure tools ── Azure
   ├──── Deepgram STT / edge-tts
   ├──── Supabase PostgreSQL (membership, settings, memory, audit)
   ├──── Supabase pgvector (tenant-filtered RAG)
   └──── Redis (distributed rate limits)
```

The frontend build is served by FastAPI in production. The audio worklet performs
stateful sample-rate conversion to exact 16 kHz, fixed 20 ms PCM frames, and VAD.

## Requirements

- Python 3.12
- Node.js 22.22.2+
- Supabase project with asymmetric JWT signing keys
- Redis 7+
- Groq and Deepgram API keys
- Azure CLI for local development or workload identity for production
- `uv` 0.12.7

## Database and authentication

1. Create a new Supabase project.
2. Run [`docs/supabase_schema.sql`](docs/supabase_schema.sql) in the SQL editor.
3. Enable the desired Supabase Auth providers.
4. Copy `.env.example` to `.env` and configure the backend service-role key.
5. Copy `frontend/.env.example` to `frontend/.env` and configure only the public
   Supabase URL and publishable key.

`SUPABASE_PUBLISHABLE_KEY` in the root `.env` is used only as a Docker frontend build
argument; it is intentionally public. The service-role key is never passed to Vite.

New users receive a personal tenant and `owner` membership through the schema trigger.
Configure that tenant's Azure scope:

```sql
UPDATE public.tenants
SET azure_subscription_id = '00000000-0000-0000-0000-000000000000',
    allowed_resource_groups = ARRAY['production', 'staging']
WHERE id = '<user-or-tenant-uuid>';
```

An empty allowlist denies Azure access. Use `ARRAY['*']` only for a deliberately
subscription-wide tenant.

For shared tenants, create a tenant and `tenant_memberships` rows administratively.
Never place a service-role/secret key in `frontend/.env`.

## Local development

```bash
uv sync --frozen --all-groups
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:3000>. The Vite server proxies `/api`, `/ws`, and `/static`.
Run `az login` when `AZURE_AUTH_METHOD=cli`.

## Configuration

See [`.env.example`](.env.example). Production startup fails closed when authentication,
Redis, credentials, origin allowlists, or workload identity settings are unsafe.

Important controls:

| Variable | Default | Purpose |
|---|---:|---|
| `ENVIRONMENT` | `development` | Use `production` to enable fail-closed validation |
| `ALLOWED_ORIGINS` | local Vite origins | HTTP and WebSocket browser allowlist |
| `ALLOWED_HOSTS` | localhost | Host-header allowlist |
| `SUPABASE_SERVICE_ROLE_KEY` | none | Backend-only database key |
| `REDIS_URL` | none | Required for distributed production rate limiting |
| `AZURE_AUTH_METHOD` | `cli` in dev | Must be `default` in production |
| `MAX_UPLOAD_BYTES` | 10 MiB | Streamed upload limit |
| `MAX_AUDIO_BYTES` | 960,000 | 30 seconds of 16 kHz PCM |
| `TURN_TIMEOUT_SECONDS` | 120 | Agent turn deadline |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | none | Enables FastAPI/httpx OTLP traces |

Tenant settings in the dashboard apply to the next turn: TTS voice, default region/resource
group, supplemental prompt, and disabled tools. Server permissions always take precedence.

## HTTP API

`/livez` and `/api/health` are public liveness endpoints. `/readyz` returns 503 until
OIDC, Supabase, and Redis are ready. All other `/api/*` routes require:

```http
Authorization: Bearer <Supabase access token>
X-Tenant-ID: <tenant UUID>
```

Main routes:

- `GET /api/session`
- `GET /api/tenant` (Azure scope is provisioned by platform operations)
- `GET /api/voices`, `GET /api/tools`
- `GET|PUT /api/settings`
- `GET|POST /api/knowledge`, `DELETE /api/knowledge/{id}`
- `GET /api/conversations`

## WebSocket protocol

Browsers cannot set an Authorization header during a WebSocket handshake. The frontend
offers two subprotocol values: `bearer` and the short-lived access JWT. The server selects
only `bearer`, so the JWT is not reflected. `tenant_id` is a non-secret query parameter and
is verified against current database membership.

Control messages include `text`, `speech_start`, `audio_end`, `interrupt`, `clear`, and
`approval_decision`. Server events include `status`, `transcript`, `response`,
`approval_required`, `approval_result`, `audio_start`, `audio_end`, and `audio_cancel`.
Binary client frames are 16 kHz signed little-endian PCM; binary server frames are MP3.

## Quality gates

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=backend --cov-branch
uv run pip-audit --disable-pip -r requirements.lock

cd frontend
npm ci
npm audit --audit-level=high
npm run lint
npm test
npm run build
```

GitHub Actions runs the same checks and builds the final container. Python installations
use `uv.lock`; `requirements.lock` is a hash-verified compatibility export.

## Container

```bash
docker compose up --build
```

The image is multi-stage, runs as a non-root user without Linux capabilities, contains no
Node runtime or Azure CLI, serves the compiled React application, and supports a read-only
root filesystem. Put TLS/WAF ingress in front of port 8000 and deploy immutable image
digests. The application drains WebSockets during graceful shutdown.

Compose intentionally uses `DefaultAzureCredential`; provide workload/service-principal
environment credentials when it is run outside Azure.

## Operational notes

- Product audit records are tenant-scoped and grouped by immutable turn IDs.
- Application logs are JSON and include trace IDs when OTLP is configured; credentials,
  prompts, and audio are not logged.
- RAG ingestion is size/page/chunk bounded and uses maintained `pypdf`.
- Azure mutations are never retried automatically because their result can be uncertain.
- Back up Supabase according to its PITR policy and set retention for `activity_log`.
