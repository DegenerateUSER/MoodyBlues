# MoodyBlues

> **Talk to your Azure cloud — voice-controlled infrastructure management powered by AI.**

MoodyBlues is a full-stack AI assistant that lets you manage Azure cloud resources through natural language, either by speaking into your microphone or typing commands. You say "List my VMs in East US" and MoodyBlues transcribes it, runs the right Azure API call, and reads the result back to you in a natural voice — all in real time.

---

## Table of Contents

- [Features](#features)
- [System Architecture](#system-architecture)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
  - [1. Clone the repo](#1-clone-the-repo)
  - [2. Backend setup](#2-backend-setup)
  - [3. Environment variables](#3-environment-variables)
  - [4. Supabase database setup](#4-supabase-database-setup)
  - [5. Azure authentication](#5-azure-authentication)
  - [6. Frontend setup](#6-frontend-setup)
  - [7. Run the application](#7-run-the-application)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [WebSocket Protocol](#websocket-protocol)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Roadmap](#roadmap)

---

## Features

### Voice Interface
- **Real-time microphone capture** with browser-native echo cancellation and noise suppression
- **Voice Activity Detection (VAD)** — automatically detects when you start and stop speaking using energy-based analysis with EMA smoothing
- **Barge-in support** — interrupt the agent mid-response by speaking; it stops and listens immediately
- **Audio resampling** — downsamples browser 48 kHz mic audio to 16 kHz PCM before sending to the server

### AI Agent
- **Natural language understanding** powered by Groq's `llama-3.3-70b-versatile` (128K context, ~300 tok/s)
- **Multi-step tool calling** via LangGraph — the agent can chain multiple Azure API calls to answer complex questions
- **Session context injection** — user preferences and conversation history are injected into the system prompt each turn
- **Confirms before destructive actions** (e.g., stopping a VM)

### Azure Integration
| Tool | What it does |
|------|-------------|
| `list_azure_vms` | Lists all VMs with name, resource group, location, and power state |
| `get_vm_details` | Full VM spec: OS, size, disks, NICs, tags |
| `start_azure_vm` | Starts a deallocated VM |
| `stop_azure_vm` | Stops (deallocates) a running VM |
| `list_storage_accounts` | Lists all storage accounts |
| `list_containers` | Lists containers in a storage account |
| `list_blobs` | Lists blobs with sizes (up to 50) |
| `get_vm_cpu_usage` | CPU % over last hour (5-min intervals) with bar chart |

### Memory & Personalization
- **Persistent memory across sessions** — conversation history stored in Supabase PostgreSQL
- **User preference storage** — the agent can remember things like your preferred region or resource group
- **Session continuation** — returning users pick up where they left off

### Knowledge Base (RAG)
- **Document upload** — drag-and-drop PDF, TXT, or Markdown files
- **Automatic chunking & embedding** — documents split at 1000 chars with 200 char overlap, embedded with `all-MiniLM-L6-v2` (local, no API key)
- **Vector search** — ChromaDB cosine similarity search against uploaded docs
- **Document management** — list and delete indexed documents from the dashboard

### Text-to-Speech
- **Microsoft Neural TTS** via `edge-tts` — completely free, no API key
- **300+ voice options** across languages, genders, and accents
- **MP3 streaming** — audio chunks streamed over WebSocket as they are generated

### React Dashboard
| Page | Description |
|------|-------------|
| **Chat** | Voice/text interface with real-time status, transcript, and agent response display |
| **Settings** | Configure TTS voice, default region/resource group, system prompt, and enable/disable tools |
| **Knowledge** | Upload and manage RAG documents |
| **Logs** | Paginated conversation history with full-text search |

---

## System Architecture

See [`docs/HLD.md`](docs/HLD.md) for the full High-Level Design and architecture diagram.

See [`docs/DFD.md`](docs/DFD.md) for Data Flow Diagrams (Level 0, 1, and 2).

---

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Frontend** | React 19 + Vite | UI framework |
| **Styling** | Tailwind CSS v4 + DaisyUI v5 | Component library, dark theme |
| **HTTP Client** | Axios | REST API calls |
| **Backend** | FastAPI + Uvicorn | Async HTTP + WebSocket server |
| **Agent Framework** | LangGraph + LangChain | Multi-step tool-calling agent |
| **LLM** | Groq (`llama-3.3-70b-versatile`) | Natural language understanding, free tier |
| **Speech-to-Text** | Deepgram SDK v6 (`nova-2`) | Audio transcription |
| **Text-to-Speech** | edge-tts v7 | Neural voice synthesis, free |
| **Azure Auth** | `AzureCliCredential` | Local dev via `az login` |
| **Azure SDKs** | azure-mgmt-compute/storage/monitor | Cloud resource management |
| **Memory DB** | Supabase (PostgreSQL) | Conversation history, preferences |
| **Vector DB** | ChromaDB (local SQLite) | RAG document embeddings |
| **Embeddings** | all-MiniLM-L6-v2 (local) | Document and query embeddings, no API key |

---

## Prerequisites

Before you begin, make sure you have:

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | 3.10+ | Used for the backend |
| Node.js | 18+ | Used for the frontend |
| Azure CLI | Latest | Run `az login` for authentication |
| Azure Subscription | — | Active subscription with VMs/storage |
| Deepgram account | — | Free $200 credit at [console.deepgram.com](https://console.deepgram.com) |
| Groq account | — | Free at [console.groq.com](https://console.groq.com) |
| Supabase project | — | Free at [supabase.com](https://supabase.com) |

---

## Quick Start

### 1. Clone the repo

```bash
git clone https://github.com/your-username/MoodyBlues.git
cd MoodyBlues
```

### 2. Backend setup

```bash
# Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate        # macOS/Linux
# venv\Scripts\activate         # Windows

# Install all Python dependencies
pip install -r requirements.txt
```

> **Note:** The first time ChromaDB initialises (or you upload a document), it will download the `all-MiniLM-L6-v2` embedding model (~22 MB). This happens once and is cached automatically.

### 3. Environment variables

Copy the example file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:

```env
# Deepgram — https://console.deepgram.com
DEEPGRAM_API_KEY=your_deepgram_key_here

# Groq — https://console.groq.com
GROQ_API_KEY=your_groq_key_here

# Azure — run `az login` for local dev; subscription ID from Azure Portal
AZURE_SUBSCRIPTION_ID=your_subscription_id_here

# Supabase — https://supabase.com → Project Settings → API
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your_supabase_anon_key_here
```

### 4. Supabase database setup

Go to your Supabase project → **SQL Editor** and run the complete schema:

```bash
# All required tables are in one file:
docs/supabase_schema.sql
```

Open `docs/supabase_schema.sql`, copy the contents, paste into the Supabase SQL editor, and click **Run**.

This creates:
- `users` — session tracking
- `conversations` — chat history per user
- `user_preferences` — key-value preference store
- `agent_settings` — dashboard-configurable agent settings
- `activity_log` — full audit log with full-text search index

### 5. Azure authentication

```bash
# Log in with the Azure CLI (one-time setup)
az login

# Verify your subscription is active
az account show
```

MoodyBlues uses `AzureCliCredential` — no service principal or secrets needed for local development.

### 6. Frontend setup

```bash
cd frontend
npm install
```

### 7. Run the application

Open **two terminals**:

**Terminal 1 — Backend:**
```bash
# From project root, with venv active
source venv/bin/activate
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Then open your browser at **http://localhost:3000**.

The Vite dev server proxies all `/api/*` and `/ws` requests to the FastAPI backend on port 8000, so no CORS issues.

---

## Configuration

All agent settings can be changed from the **Settings page** in the dashboard without restarting the server. They are stored in Supabase and take effect on the next conversation turn.

| Setting | Default | Description |
|---------|---------|-------------|
| `tts_voice` | `en-US-AriaNeural` | Microsoft Neural TTS voice |
| `default_region` | *(empty)* | Azure region injected into the system prompt |
| `default_resource_group` | *(empty)* | Azure resource group injected into the system prompt |
| `system_prompt` | *(empty)* | Additional instructions appended to the base system prompt |
| `enabled_tools` | `[]` (all enabled) | JSON array of tool names to disable |

To list all available TTS voices:
```
GET /api/voices
```

---

## API Reference

### Health

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Returns `{"status": "ok", "version": "0.2.0"}` |

### Tools & Voices

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/tools` | List all available agent tools |
| `GET` | `/api/voices` | List available TTS voices (filtered to English by default) |

### Settings

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/settings` | Get all agent settings as a flat object |
| `PUT` | `/api/settings` | Upsert one or more settings |

**PUT `/api/settings` body example:**
```json
{
  "tts_voice": "en-GB-SoniaNeural",
  "default_region": "eastus"
}
```

### Knowledge Base (RAG)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/knowledge` | Get stats and list of indexed documents |
| `POST` | `/api/knowledge/upload` | Upload a file (PDF, TXT, MD) — `multipart/form-data`, field: `file` |
| `DELETE` | `/api/knowledge/{doc_id}` | Delete a document and all its chunks |

**GET `/api/knowledge` response:**
```json
{
  "total_chunks": 124,
  "total_documents": 3,
  "documents": [
    {
      "doc_id": "uuid",
      "filename": "azure-vm-guide.pdf",
      "file_type": ".pdf",
      "chunk_count": 47
    }
  ]
}
```

### Conversation Logs

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/conversations` | Paginated activity log |

**Query params:** `page` (default `1`), `page_size` (default `50`), `search` (optional full-text)

**Response:**
```json
{
  "conversations": [...],
  "has_more": true,
  "total": 312,
  "page": 1
}
```

---

## WebSocket Protocol

Connect to `ws://localhost:8000/ws?session_id={sessionId}`

The `session_id` can be any string — the frontend generates a UUID and persists it in `localStorage` so the same user always reconnects to the same session.

### Client → Server

| Message | Format | Description |
|---------|--------|-------------|
| Text command | `{"type": "text", "text": "List my VMs"}` | Send a text query |
| Audio end | `{"type": "audio_end"}` | VAD detected end of speech |
| Interrupt | `{"type": "interrupt"}` | User started speaking; stop current TTS playback |
| Clear | `{"type": "clear"}` | Reset conversation history for this session |
| Audio data | Binary frame (PCM) | Raw 16 kHz mono 16-bit signed little-endian audio |

### Server → Client

| Message | Format | Description |
|---------|--------|-------------|
| Status | `{"type": "status", "status": "listening\|processing\|speaking\|recording"}` | Pipeline state |
| Transcript | `{"type": "transcript", "text": "..."}` | User's transcribed speech |
| Response | `{"type": "response", "text": "..."}` | Agent's text response |
| Audio start | `{"type": "audio_start"}` | TTS audio stream is beginning |
| Audio data | Binary frame (MP3) | Streamed MP3 audio chunks |
| Audio end | `{"type": "audio_end"}` | TTS audio stream complete |
| Error | `{"type": "error", "message": "..."}` | Error details |

---

## Project Structure

```
MoodyBlues/
├── backend/                      # FastAPI Python backend
│   ├── main.py                   # App entry point, WebSocket handler, REST routes
│   ├── config.py                 # Settings loaded from .env
│   ├── agent/
│   │   ├── graph.py              # LangGraph agent definition & tool binding
│   │   └── prompts.py            # System prompt and session context template
│   ├── tools/
│   │   ├── azure_vm.py           # VM list/start/stop/details tools
│   │   ├── azure_storage.py      # Storage account, container, blob tools
│   │   ├── azure_monitor.py      # CPU metrics tool
│   │   └── memory_rag.py         # remember_preference, recall_preferences, search_knowledge_base tools
│   ├── voice/
│   │   ├── stt.py                # Deepgram speech-to-text
│   │   └── tts.py                # edge-tts text-to-speech
│   ├── memory/
│   │   └── supabase.py           # SupabaseMemory class (conversation history + preferences)
│   └── rag/
│       └── knowledge.py          # KnowledgeBase class (ChromaDB upload, search, delete)
│
├── frontend/                     # React 19 + Vite dashboard
│   ├── src/
│   │   ├── pages/
│   │   │   ├── ChatPage.jsx      # Voice/text chat interface
│   │   │   ├── SettingsPage.jsx  # Agent configuration
│   │   │   ├── KnowledgePage.jsx # Document upload and management
│   │   │   └── LogsPage.jsx      # Paginated conversation history
│   │   ├── components/
│   │   │   └── Layout.jsx        # Sidebar navigation
│   │   ├── hooks/
│   │   │   └── useWebSocket.js   # WebSocket + audio + VAD state management
│   │   ├── api.js                # Axios API client
│   │   ├── App.jsx               # React Router setup
│   │   └── main.jsx              # Entry point
│   ├── package.json
│   └── vite.config.js            # Dev server, proxy config
│
├── static/
│   ├── index.html                # Legacy minimal HTML UI (no React)
│   └── audio-processor.js       # AudioWorklet: mic capture, 48→16 kHz resample, VAD
│
├── docs/
│   ├── HLD.md                    # High-Level Design & architecture diagram
│   ├── DFD.md                    # Data Flow Diagrams (Level 0, 1, 2)
│   ├── supabase_schema.sql       # Complete database schema for all phases
│   └── phase4_tables.sql         # Phase 4 incremental SQL (reference)
│
├── tests/
│   ├── test_cli.py               # Phase 1 text-only CLI tester
│   └── test_phase3.py            # Phase 3 WebSocket + memory tester
│
├── chroma_db/                    # ChromaDB persistent vector store (git-ignored)
├── venv/                         # Python virtual environment (git-ignored)
├── requirements.txt              # Python dependencies
├── .env                          # Your credentials (git-ignored)
├── .env.example                  # Credential template
└── IMPLEMENTATION_PLAN.md        # 5-week phased implementation plan
```

---

## Testing

### CLI text agent (Phase 1)
Tests the LangGraph agent with text-only commands, no voice pipeline:
```bash
source venv/bin/activate
python tests/test_cli.py
```

### WebSocket + memory tester (Phase 3)
Tests WebSocket communication, memory persistence, and RAG search:
```bash
source venv/bin/activate
python test_phase3.py
```

### Manual end-to-end test
1. Start both servers (see [Run the application](#7-run-the-application))
2. Open http://localhost:3000
3. Click **Connect**, then the **microphone** button
4. Say: *"List all my virtual machines"*
5. Verify the transcript appears and the agent responds with your VMs
6. Say: *"Remember my preferred region is East US"*
7. Refresh the page and ask: *"What's my preferred region?"* — the agent should recall it

---

## Troubleshooting

If you encounter errors during setup or runtime:

1. **Run the health check script:**
   ```bash
   python check_health.py
   ```

2. **Common issues:**
   - **Supabase connection errors** → See [FIX_SUPABASE.md](FIX_SUPABASE.md)
   - **Other errors and warnings** → See [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
   - **Azure CLI warnings** → Non-critical, verify with `az account show`
   - **Groq rate limits** → Wait for automatic retry or reduce request frequency

3. **Quick fixes:**
   - Verify all environment variables: `grep -E "^[A-Z_]+=" .env`
   - Check Supabase project status at [supabase.com](https://supabase.com)
   - Confirm Azure login: `az login`
   - Reinstall dependencies: `pip install -r requirements.txt`

The application can run with limited functionality even if Supabase is unavailable (voice interface and Azure tools continue to work).

---

## Roadmap

| Phase | Status | Description |
|-------|--------|-------------|
| Phase 0 — Environment | ✅ Done | Python venv, API keys, Azure CLI auth |
| Phase 1 — Text Agent | ✅ Done | LangGraph agent + all Azure tools |
| Phase 2 — Voice Pipeline | ✅ Done | Deepgram STT, edge-tts, WebSocket, AudioWorklet VAD |
| Phase 3 — Memory & RAG | ✅ Done | Supabase memory, preferences, ChromaDB knowledge base |
| Phase 4 — React Dashboard | ✅ Done | Chat, Settings, Knowledge, Logs pages |
| Phase 5 — Polish | 🔲 Planned | Enhanced error handling, logging, demos |
| Phase 6 — Multi-Cloud | 🔲 Planned | AWS EC2 (boto3) and GCP Compute support |
| Phase 7 — Advanced TTS | 🔲 Planned | Qwen3-TTS migration, voice cloning |
| Phase 8 — Advanced Voice | 🔲 Planned | Parallel STT→LLM→TTS, latency < 600 ms |
| Phase 9 — Deployment | 🔲 Planned | Docker, Azure Container Apps, CI/CD |
| Phase 10 — Observability | 🔲 Planned | Langfuse tracing, cost tracking, latency dashboard |
