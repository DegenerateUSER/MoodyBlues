# Architecture and trust boundaries

## Request path

```mermaid
flowchart LR
  Browser -->|Supabase access JWT| API[FastAPI]
  Browser -->|bearer WebSocket subprotocol| API
  API -->|membership + tenant filters| DB[(Supabase PostgreSQL)]
  API -->|token bucket| Redis[(Redis)]
  API --> Agent[LangGraph + Groq]
  API --> Voice[Deepgram / edge-tts]
  Agent --> Guard[Tool policy + approval guard]
  Guard -->|managed identity| Azure
  Agent -->|tenant-filtered RPC| Vector[(pgvector)]
```

Supabase issues identity tokens. FastAPI validates asymmetric signatures and then verifies
active tenant membership from PostgreSQL. JWT user metadata never grants a role. Every
repository query includes tenant and user identifiers even though the backend service role
bypasses RLS; RLS independently blocks direct publishable-key access.

## Agent boundary

Each turn receives an `AgentRuntime` through a Python `ContextVar`. It contains immutable
principal/settings snapshots plus connection-local memory, cancellation, and approvals.
No user/session state is stored in module globals. Model-visible tools are the intersection
of role permissions and tenant-disabled tools, and every tool checks authorization again.

VM mutation tools cannot mutate Azure. They create a short-lived `PendingApproval` over a
canonical hash of tool name and arguments. The UI sends a structured decision containing
only the approval ID. On approval, the server consumes it once and invokes a non-model
executor with the original arguments and an unforgeable in-process grant.

## Voice concurrency

The WebSocket receive loop remains active while STT, agent, tools, and streaming TTS run in
a child task. `speech_start` or `interrupt` sets cooperative cancellation, cancels the
active task, and emits `audio_cancel`. Synchronous SDK work is bounded by semaphores and
timeouts; an already accepted Azure mutation is deliberately not retried or represented as
rolled back.

The AudioWorklet carries resampling phase across render quanta and emits exact 20 ms,
16 kHz signed PCM frames. The browser keeps 300 ms pre-roll, limits WebSocket backpressure,
and uses MediaSource for incremental MP3 playback with a whole-file fallback.

## Persistence

- `tenant_memberships` is the authorization source of truth.
- `conversations` stores completed user/assistant turns.
- `activity_log` stores tenant/user/connection/turn-correlated audit events.
- `azure_operations` durably records submitted and completed/unknown mutation outcomes.
- `agent_settings` is tenant-scoped and snapshotted at turn start.
- `knowledge_documents` and `knowledge_chunks` use pgvector and mandatory tenant filters.
- Redis contains only disposable distributed rate-limit state.
