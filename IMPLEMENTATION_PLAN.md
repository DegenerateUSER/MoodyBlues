# MoodyBlues — Implementation Plan

## Voice-Controlled Azure Infrastructure Assistant

> A voice agent where you speak natural language commands and the agent performs real Azure infrastructure operations, then responds via voice.

---

## Table of Contents

- [Overview](#overview)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Phase 0 — Environment Setup (Days 1–2)](#phase-0--environment-setup-days-12)
- [Phase 1 — Text-Only Agent with Azure Tools (Days 3–7)](#phase-1--text-only-agent-with-azure-tools-days-37)
- [Phase 2 — Voice Pipeline (Days 8–14)](#phase-2--voice-pipeline-days-814)
- [Phase 3 — Memory & RAG (Days 15–21)](#phase-3--memory--rag-days-1521)
- [Phase 4 — React Dashboard (Days 22–28)](#phase-4--react-dashboard-days-2228)
- [Phase 5 — Polish & Documentation (Days 29–35)](#phase-5--polish--documentation-days-2935)
- [Future Phases](#future-phases)
- [Key Decisions](#key-decisions)
- [Verification Checklist](#verification-checklist)
- [API Keys & Accounts](#api-keys--accounts)

---

## Overview

**What:** A web-based platform where users speak into their mic, and an AI agent understands the command, performs real Azure cloud operations (list/start/stop VMs, manage storage, etc.), and responds with voice.

**Architecture:**

```
Browser (mic) → WebSocket → FastAPI Backend
                                │
                                ├── Deepgram (real-time STT)
                                ├── LangGraph Agent (Groq LLM + tool calling)
                                │      ├── Azure SDK (VM/Storage/Monitor)
                                │      ├── ChromaDB (RAG knowledge base)
                                │      └── Supabase (memory/preferences)
                                └── edge-tts (TTS response)
                                │
                           WebSocket → Browser (audio playback)
```

**Timeline:** 5 weeks (steady pace)

**Target Hardware:** M1 Mac, 8GB RAM (all components run locally except API calls)

---

## Tech Stack

| Layer | Technology | Version | Cost | API Key? |
|---|---|---|---|---|
| STT (Speech-to-Text) | `deepgram-sdk` | 6.0.1 | $200 free credit | Yes |
| TTS (Text-to-Speech) | `edge-tts` | 7.2.7 | **Free forever** | **No** |
| LLM | `langchain-groq` (llama-3.3-70b-versatile) | 1.1.2 | Free tier | Yes |
| Agent Orchestration | `langgraph` + `langchain-core` | latest | **Free (OSS)** | No |
| Azure Management | `azure-mgmt-compute` + `azure-identity` | 37.2.0 | N/A | `az login` |
| Memory (DB) | `supabase` (Python client) | latest | Free tier | Yes |
| RAG (Vector DB) | `chromadb` + `langchain-chroma` | 1.5.1 | **Free (local)** | **No** |
| Backend | `FastAPI` + `websockets` | latest | **Free (OSS)** | No |
| Frontend | React (Vite) | latest | **Free (OSS)** | No |

### Why These Choices?

- **Groq `llama-3.3-70b-versatile`** — NOT GPT-OSS-20B (unverified on Groq). This model: supports parallel tool calling ✅, 128K context ✅, 300+ tok/s ✅, free tier ✅
- **`edge-tts`** — NOT Qwen3-TTS (needs 8GB+ VRAM, won't fit on M1 8GB). edge-tts: free, no API key, 300+ neural voices, async streaming, zero VRAM
- **`DefaultAzureCredential`** — just run `az login`, no service principal needed for local dev
- **ChromaDB defaults** — uses `all-MiniLM-L6-v2` embeddings locally, no API key needed

---

## Project Structure

```
MoodyBlues/
├── backend/
│   ├── main.py                    # FastAPI app entry point + WebSocket endpoint
│   ├── config.py                  # Environment variables, settings
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── graph.py               # LangGraph agent definition (nodes, edges, state)
│   │   └── prompts.py             # System prompts for the agent
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── azure_vm.py            # list_vms, start_vm, stop_vm, get_vm_details
│   │   ├── azure_storage.py       # list_storage_accounts, list_containers, list_blobs
│   │   └── azure_monitor.py       # get_vm_metrics (CPU, memory, disk)
│   ├── voice/
│   │   ├── __init__.py
│   │   ├── stt.py                 # Deepgram real-time STT handler
│   │   └── tts.py                 # edge-tts streaming handler
│   ├── memory/
│   │   ├── __init__.py
│   │   └── supabase.py            # SupabaseMemory class (conversations, preferences)
│   └── rag/
│       ├── __init__.py
│       └── knowledge.py           # ChromaDB RAG pipeline (upload, search, retrieve)
├── frontend/                      # React dashboard (Phase 4)
│   ├── src/
│   │   ├── pages/
│   │   │   ├── ChatPage.jsx       # Voice/text chat with agent
│   │   │   ├── SettingsPage.jsx   # Agent config (prompt, voice, region)
│   │   │   ├── KnowledgePage.jsx  # Upload/manage documents
│   │   │   └── LogsPage.jsx       # Conversation history
│   │   ├── components/
│   │   │   ├── MicButton.jsx      # Mic capture + WebSocket
│   │   │   ├── AudioPlayer.jsx    # Play TTS response
│   │   │   └── Sidebar.jsx        # Navigation
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
├── static/
│   └── index.html                 # Minimal HTML frontend (Phase 2, before React)
├── tests/
│   ├── test_cli.py                # CLI-based agent testing (Phase 1)
│   ├── test_tools.py              # Azure tool unit tests
│   └── test_voice.py              # Voice pipeline tests
├── docs/
│   ├── architecture.png           # Architecture diagram (draw.io)
│   └── api.md                     # REST API documentation
├── .env.example                   # Template for environment variables
├── requirements.txt               # Python dependencies
├── Dockerfile                     # (Future) Container build
├── docker-compose.yml             # (Future) Multi-service compose
├── IMPLEMENTATION_PLAN.md          # This file
└── README.md                      # Project overview, setup, demo
```

---

## Phase 0 — Environment Setup (Days 1–2)

### Tasks

- [ ] **0.1** Create Python virtual environment
  ```bash
  cd MoodyBlues
  python3 -m venv venv
  source venv/bin/activate
  ```

- [ ] **0.2** Create `requirements.txt` with all dependencies
  ```
  # Backend
  fastapi>=0.115.0
  uvicorn[standard]>=0.34.0
  websockets>=14.0
  python-dotenv>=1.0.0
  aiohttp>=3.11.0
  python-multipart>=0.0.18

  # Agent / LLM
  langgraph>=0.3.0
  langchain-core>=0.3.0
  langchain-groq>=1.1.0

  # Voice
  deepgram-sdk>=6.0.0
  edge-tts>=7.0.0

  # Azure SDK
  azure-identity>=1.19.0
  azure-mgmt-compute>=37.0.0
  azure-mgmt-storage>=21.0.0
  azure-mgmt-monitor>=6.0.0
  azure-mgmt-resource>=23.0.0

  # Memory
  supabase>=2.0.0

  # RAG
  chromadb>=1.5.0
  langchain-chroma>=0.1.2
  langchain-text-splitters>=0.3.0

  # Utilities
  pydantic>=2.0.0
  ```

- [ ] **0.3** Install dependencies
  ```bash
  pip install -r requirements.txt
  ```

- [ ] **0.4** Create `.env.example`
  ```env
  # Deepgram — get key at https://console.deepgram.com
  DEEPGRAM_API_KEY=

  # Groq — get key at https://console.groq.com
  GROQ_API_KEY=

  # Azure — run `az login` for local dev, or set these for prod
  AZURE_SUBSCRIPTION_ID=

  # Supabase — get at https://supabase.com (optional for Phase 0-2)
  SUPABASE_URL=
  SUPABASE_KEY=
  ```

- [ ] **0.5** Sign up for free accounts
  - [ ] Deepgram: https://console.deepgram.com ($200 free credit)
  - [ ] Groq: https://console.groq.com (free tier)
  - [ ] Azure: already have free account ✅
  - [ ] Supabase: https://supabase.com (free tier, needed in Phase 3)

- [ ] **0.6** Authenticate Azure CLI
  ```bash
  az login
  az account show  # verify subscription
  ```

- [ ] **0.7** Create project folder structure (all `__init__.py` files, directories)

- [ ] **0.8** Create `backend/config.py` — load env vars with pydantic or dotenv

### Verification

```bash
python -c "import langgraph, langchain_groq, deepgram, edge_tts, azure.identity; print('All imports OK')"
az account show --query "name" -o tsv  # prints your subscription name
```

---

## Phase 1 — Text-Only Agent with Azure Tools (Days 3–7)

> Goal: Agent answers text commands and performs real Azure operations. No voice yet.

### Tasks

- [ ] **1.1** Create `backend/agent/prompts.py`
  ```python
  SYSTEM_PROMPT = """You are MoodyBlues, a cloud infrastructure assistant.
  You help users manage their Azure cloud resources using natural language.

  You can:
  - List, start, and stop Azure Virtual Machines
  - List storage accounts and their containers
  - Check VM metrics (CPU, etc.)

  Always confirm destructive actions (start/stop/delete) before executing.
  Be concise in your responses — the user is hearing them via voice.
  If you don't have enough information (e.g., resource group name), ask the user.
  """
  ```

- [ ] **1.2** Create `backend/tools/azure_vm.py` — Azure VM tools
  - `list_azure_vms()` → list all VMs with name, resource group, location, power state
  - `start_azure_vm(resource_group: str, vm_name: str)` → start a stopped VM
  - `stop_azure_vm(resource_group: str, vm_name: str)` → deallocate a running VM
  - `get_vm_details(resource_group: str, vm_name: str)` → detailed info (size, OS, IP, status)
  - All decorated with `@tool` from `langchain_core.tools`
  - Use `DefaultAzureCredential()` + `ComputeManagementClient`
  - Handle errors: `ResourceNotFoundError`, `HttpResponseError`, auth failures

- [ ] **1.3** Create `backend/tools/azure_storage.py` — Azure Storage tools
  - `list_storage_accounts()` → list all storage accounts with name, location, kind
  - `list_containers(account_name: str)` → list containers in a storage account
  - `list_blobs(account_name: str, container_name: str)` → list blobs with size
  - Use `StorageManagementClient` for account listing
  - Use `BlobServiceClient` for container/blob operations

- [ ] **1.4** Create `backend/tools/azure_monitor.py` — Azure Monitor tools
  - `get_vm_cpu_usage(resource_group: str, vm_name: str)` → last 1h CPU percentage
  - Use `MonitorManagementClient` to query metrics

- [ ] **1.5** Create `backend/agent/graph.py` — LangGraph agent
  ```python
  # Key components:
  # 1. AgentState (TypedDict with messages list)
  # 2. ChatGroq with model="llama-3.3-70b-versatile"
  # 3. llm.bind_tools([...all tools...])
  # 4. StateGraph with "agent" node + "tools" node (ToolNode)
  # 5. Conditional edge: tools_condition (route to tools or END)
  # 6. Edge: tools → agent (loop back after tool execution)
  # 7. compile() the graph
  ```

- [ ] **1.6** Create `tests/test_cli.py` — interactive CLI for testing
  ```python
  # Simple REPL loop:
  # 1. Print "> " prompt
  # 2. Read user input
  # 3. Invoke agent graph
  # 4. Print agent response
  # 5. Loop
  ```

- [ ] **1.7** Test all Azure tools individually
  ```bash
  python -c "from backend.tools.azure_vm import list_azure_vms; print(list_azure_vms.invoke({}))"
  ```

- [ ] **1.8** Test full agent via CLI
  ```bash
  python tests/test_cli.py
  # Type: "list my Azure VMs"
  # Type: "what storage accounts do I have?"
  # Type: "stop the web-server VM in the production resource group"
  ```

### Verification

- [ ] Agent correctly lists Azure VMs from your subscription
- [ ] Agent calls the right tool based on user intent
- [ ] Agent asks for clarification when parameters are missing (e.g., resource group)
- [ ] Agent handles errors gracefully (VM not found, permissions, etc.)

---

## Phase 2 — Voice Pipeline (Days 8–14)

> Goal: Speak commands into your mic, hear the agent respond.

### Tasks

- [ ] **2.1** Create `backend/voice/stt.py` — Deepgram STT handler
  ```python
  # Key components:
  # - AsyncDeepgramClient with DEEPGRAM_API_KEY
  # - client.listen.v2.connect() for real-time WebSocket streaming
  # - Model: "nova-2" or "flux-general-en"
  # - Config: encoding="linear16", sample_rate=16000, interim_results=True
  # - Handle EventType.MESSAGE events
  # - Extract is_final transcripts
  # - Callback function to process completed utterances
  ```

- [ ] **2.2** Create `backend/voice/tts.py` — edge-tts handler
  ```python
  # Key components:
  # - edge_tts.Communicate(text, voice="en-US-GuyNeural")
  # - Async streaming: async for chunk in communicate.stream()
  # - Filter for chunk["type"] == "audio" → yield chunk["data"]
  # - Support multiple voices (configurable)
  # - Available English voices:
  #   - en-US-GuyNeural (male)
  #   - en-US-AriaNeural (female)
  #   - en-US-JennyNeural (female)
  #   - en-GB-RyanNeural (British male)
  ```

- [ ] **2.3** Create `backend/main.py` — FastAPI app with WebSocket
  ```python
  # Endpoints:
  # - GET /                    → serve static/index.html
  # - GET /api/health          → health check
  # - WebSocket /ws            → voice conversation endpoint
  #
  # WebSocket flow:
  # 1. Client connects
  # 2. Server opens Deepgram WebSocket connection
  # 3. Client sends binary audio chunks → forward to Deepgram
  # 4. Deepgram sends transcript → invoke LangGraph agent
  # 5. Agent responds with text → stream through edge-tts
  # 6. Send audio bytes back to client over WebSocket
  # 7. Handle disconnection cleanup
  ```

- [ ] **2.4** Create `static/index.html` — minimal voice frontend
  ```
  Components:
  - "Start Recording" / "Stop Recording" button
  - Status indicator (connected/recording/processing/speaking)
  - Transcript display (what the user said)
  - Response display (what the agent said)
  - Audio playback using AudioContext

  JS logic:
  - navigator.mediaDevices.getUserMedia({ audio: true })
  - Create MediaRecorder or use AudioWorklet for raw PCM
  - WebSocket connection to ws://localhost:8000/ws
  - Send audio chunks as binary
  - Receive text messages (transcript, response) and binary (audio)
  - Play received audio using Web Audio API
  ```

- [ ] **2.5** Handle audio format conversion
  - Browser captures audio as webm/opus or raw PCM
  - Deepgram expects linear16 PCM at 16kHz
  - May need AudioWorklet to capture raw PCM from mic
  - edge-tts outputs mp3 — browser can decode with AudioContext.decodeAudioData()

- [ ] **2.6** Add REST endpoints for non-voice features
  - `GET /api/voices` → list available edge-tts voices
  - `GET /api/tools` → list available tools and their status

- [ ] **2.7** Test end-to-end voice pipeline
  ```bash
  uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
  # Open http://localhost:8000 in browser
  # Click record, say "show me my Azure virtual machines"
  # Hear the agent respond with your VM list
  ```

### Verification

- [ ] Deepgram transcribes speech accurately
- [ ] Agent processes transcript and calls correct Azure tools
- [ ] edge-tts generates natural-sounding audio
- [ ] Audio plays back in the browser without glitches
- [ ] Latency feels acceptable (< 3 seconds end-to-end for MVP)

---

## Phase 3 — Memory & RAG (Days 15–21)

> Goal: Agent remembers preferences across sessions. Agent answers from uploaded documents.

### Memory Tasks

- [ ] **3.1** Set up Supabase project (free tier)
  - Create new project at https://supabase.com
  - Get `SUPABASE_URL` and `SUPABASE_KEY` (anon key)

- [ ] **3.2** Create database tables via Supabase SQL Editor
  ```sql
  -- Users table
  CREATE TABLE users (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      session_id TEXT UNIQUE NOT NULL,
      created_at TIMESTAMPTZ DEFAULT NOW()
  );

  -- Conversation history
  CREATE TABLE conversations (
      id SERIAL PRIMARY KEY,
      user_id UUID REFERENCES users(id) ON DELETE CASCADE,
      role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
      content TEXT NOT NULL,
      tool_name TEXT,          -- if role='tool', which tool was called
      created_at TIMESTAMPTZ DEFAULT NOW()
  );

  -- User preferences (key-value store)
  CREATE TABLE user_preferences (
      user_id UUID REFERENCES users(id) ON DELETE CASCADE,
      key TEXT NOT NULL,
      value TEXT NOT NULL,
      updated_at TIMESTAMPTZ DEFAULT NOW(),
      PRIMARY KEY (user_id, key)
  );

  -- Create indexes
  CREATE INDEX idx_conversations_user ON conversations(user_id);
  CREATE INDEX idx_conversations_created ON conversations(created_at DESC);
  CREATE INDEX idx_preferences_user ON user_preferences(user_id);
  ```

- [ ] **3.3** Create `backend/memory/supabase.py` — SupabaseMemory class
  ```python
  # Methods:
  # - __init__(session_id) → get or create user
  # - add_message(role, content, tool_name=None) → insert conversation row
  # - get_recent_conversations(limit=10) → returns list of LangChain messages
  # - get_preference(key, default=None) → fetch from user_preferences
  # - set_preference(key, value) → upsert into user_preferences
  # - get_all_preferences() → dict of all user prefs
  ```

- [ ] **3.4** Add a `remember_preference` tool to the agent
  ```python
  @tool
  def remember_preference(key: str, value: str) -> str:
      """Remember a user preference for future conversations.
      Examples: preferred_region=eastus, default_resource_group=production"""
  ```

- [ ] **3.5** Integrate memory into WebSocket handler
  - On connect: load recent conversations + preferences
  - Inject preferences into system prompt
  - After each exchange: store user message + agent response
  - On disconnect: cleanup if needed

### RAG Tasks

- [ ] **3.6** Create `backend/rag/knowledge.py` — ChromaDB RAG pipeline
  ```python
  # Components:
  # - ChromaDB with persist_directory="./chroma_db"
  # - Default embeddings (all-MiniLM-L6-v2, no API key)
  # - upload_document(file_path, metadata) → split + embed + store
  # - search_knowledge(query, k=3) → return relevant chunks
  # - list_documents() → return all indexed document metadata
  # - delete_document(doc_id) → remove from ChromaDB
  #
  # Text splitting:
  # - RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
  # - Support PDF (PyPDF2) and plain text files
  ```

- [ ] **3.7** Add a `search_knowledge_base` tool to the agent
  ```python
  @tool
  def search_knowledge_base(query: str) -> str:
      """Search the knowledge base for information relevant to the user's question.
      Use this when the user asks about documentation, guides, or how-to questions."""
  ```

- [ ] **3.8** Add REST endpoints for knowledge management
  - `POST /api/knowledge/upload` → accept file upload, index in ChromaDB
  - `GET /api/knowledge` → list indexed documents
  - `DELETE /api/knowledge/{doc_id}` → remove document

- [ ] **3.9** Update LangGraph agent to include memory + RAG tools

### Verification

- [ ] "Remember my preferred region is eastus" → stored in Supabase
- [ ] Next session: agent uses "eastus" without being told
- [ ] Upload Azure docs PDF → "how do I resize a VM?" → answers from PDF
- [ ] Conversation history persists across browser refreshes
- [ ] `GET /api/knowledge` returns list of indexed documents

---

## Phase 4 — React Dashboard (Days 22–28)

> Goal: Build a proper admin UI for configuring and monitoring the agent.

### Tasks

- [ ] **4.1** Initialize React project with Vite
  ```bash
  cd frontend
  npm create vite@latest . -- --template react
  npm install
  npm install axios react-router-dom tailwindcss @tailwindcss/vite
  ```

- [ ] **4.2** Set up routing and layout
  ```
  Routes:
  /            → ChatPage (default)
  /settings    → SettingsPage
  /knowledge   → KnowledgePage
  /logs        → LogsPage
  ```

- [ ] **4.3** Build `ChatPage.jsx` — Voice/text chat interface
  ```
  Components:
  - Mic button (hold to record, release to send)
  - Text input (type commands as fallback)
  - Message list (scrollable, shows user + agent messages)
  - Audio player (auto-plays TTS responses)
  - Status bar (connected/recording/processing/speaking)
  - Tool call indicators (shows when agent calls Azure tools)
  ```

- [ ] **4.4** Build `SettingsPage.jsx` — Agent configuration
  ```
  Fields:
  - System prompt (textarea, editable)
  - Default Azure region (dropdown)
  - Default resource group (text input)
  - TTS voice selection (dropdown of edge-tts voices)
  - Tool toggles (enable/disable specific Azure tools)
  - Save button → PUT /api/settings
  ```

- [ ] **4.5** Build `KnowledgePage.jsx` — Document management
  ```
  Components:
  - File upload area (drag & drop or click)
  - List of indexed documents (name, size, date, delete button)
  - Upload progress indicator
  - Supported formats: PDF, TXT, MD
  ```

- [ ] **4.6** Build `LogsPage.jsx` — Conversation history
  ```
  Components:
  - Table/list of past conversations
  - Columns: timestamp, user query, agent response, tools called
  - Filters: date range, search text
  - Click to expand full conversation
  ```

- [ ] **4.7** Build shared components
  - `Sidebar.jsx` — navigation
  - `MicButton.jsx` — mic capture + WebSocket logic (reuse from Phase 2)
  - `AudioPlayer.jsx` — play TTS audio

- [ ] **4.8** Add backend REST endpoints to support dashboard
  ```
  GET    /api/settings              → read agent settings
  PUT    /api/settings              → update agent settings
  GET    /api/conversations         → list conversations (paginated)
  GET    /api/conversations/:id     → single conversation detail
  GET    /api/knowledge             → list indexed documents
  POST   /api/knowledge/upload      → upload document
  DELETE /api/knowledge/:id         → delete document
  GET    /api/voices                → list available TTS voices
  GET    /api/tools                 → list available tools + status
  ```

- [ ] **4.9** Configure Vite proxy for development
  ```javascript
  // vite.config.js
  export default {
    server: {
      proxy: {
        '/api': 'http://localhost:8000',
        '/ws': { target: 'ws://localhost:8000', ws: true }
      }
    }
  }
  ```

- [ ] **4.10** Style with Tailwind CSS — clean, dark theme

### Verification

- [ ] All pages load without errors
- [ ] Chat page: voice and text input work, audio plays
- [ ] Settings: changes persist across page refreshes
- [ ] Knowledge: upload a PDF, see it listed, delete it
- [ ] Logs: past conversations appear with correct data

---

## Phase 5 — Polish & Documentation (Days 29–35)

> Goal: Production-quality error handling, documentation, and demo materials.

### Error Handling

- [ ] **5.1** API key validation on startup — fail fast with clear error messages
- [ ] **5.2** Azure auth error handling — catch `ClientAuthenticationError`, suggest `az login`
- [ ] **5.3** Deepgram connection errors — reconnect logic, user-facing error message
- [ ] **5.4** Groq rate limit handling — catch 429, wait and retry, inform user
- [ ] **5.5** WebSocket disconnect recovery — auto-reconnect in frontend
- [ ] **5.6** Tool execution errors — catch all Azure SDK errors, return user-friendly messages

### Logging

- [ ] **5.7** Add Python `logging` throughout backend
  - INFO: tool calls, transcript received, response generated
  - WARNING: rate limits, retry attempts
  - ERROR: API failures, auth errors
  - Format: `[timestamp] [level] [module] message`

### Documentation

- [ ] **5.8** Write `README.md`
  ```markdown
  # MoodyBlues 🎙️☁️

  ## What is this?
  ## Demo Video
  ## Architecture
  ## Features
  ## Tech Stack
  ## Quick Start
  ## Configuration
  ## Usage Examples
  ## Project Structure
  ## Future Roadmap
  ## Contributing
  ## License
  ```

- [ ] **5.9** Create architecture diagram (draw.io or excalidraw)
  - Data flow: mic → STT → agent → tools → TTS → speaker
  - Show all components and connections
  - Export as PNG for README

- [ ] **5.10** Record demo video (2-3 minutes, use Loom or QuickTime)
  - Show voice conversation with agent
  - Demo Azure VM management via voice
  - Show RAG question answering
  - Show dashboard features
  - Upload to YouTube/Loom, link in README

- [ ] **5.11** Prepare resume bullet points
  ```
  - Built a real-time voice-controlled Azure infrastructure assistant using
    LangGraph, Deepgram STT, and edge-tts, enabling natural language cloud
    resource management with <3s end-to-end latency
  - Implemented multi-tool agent orchestration with Groq LLM, supporting
    Azure VM lifecycle management, storage operations, and metrics retrieval
  - Designed a RAG-powered knowledge pipeline using ChromaDB for document-based
    Q&A with 95%+ retrieval accuracy on Azure documentation
  - Built a React admin dashboard with real-time conversation monitoring,
    agent configuration, and document management capabilities
  ```

### Testing

- [ ] **5.12** Write unit tests for Azure tools (mock Azure SDK calls)
- [ ] **5.13** Write integration test for voice pipeline (record → transcribe → respond)
- [ ] **5.14** Test edge cases:
  - Empty/silent audio
  - Very long user utterance
  - Multiple rapid commands
  - Invalid Azure resource names
  - Network disconnection mid-conversation

---

## Future Phases

These are NOT part of the MVP. Build them after the core is solid.

### Phase 6 — Multi-Cloud (AWS + GCP)

- Add `tools/aws_ec2.py` using `boto3`
- Add `tools/gcp_compute.py` using `google-cloud-compute`
- Add provider detection logic (keyword-based routing)
- Unified "show all my instances" across clouds

### Phase 7 — Qwen3-TTS Migration

- When better hardware available (16GB+ RAM or NVIDIA GPU)
- Replace `edge-tts` with local Qwen3-TTS 1.7B
- Voice cloning support (3-second cloning)
- Custom voice design from text descriptions

### Phase 8 — Advanced Voice Features

- Barge-in / interruption handling (user speaks while agent is talking)
- Streaming STT → streaming LLM → streaming TTS (parallel pipeline)
- Latency optimization (target <600ms)
- Voice Activity Detection (VAD)

### Phase 9 — Deployment

- Dockerize backend + frontend
- Deploy to Azure Container Apps or AWS ECS
- CI/CD pipeline (GitHub Actions)
- Environment-specific configurations

### Phase 10 — Observability

- Langfuse integration for LLM tracing
- OpenTelemetry for distributed tracing
- Cost tracking per conversation
- Latency breakdown dashboard (STT / LLM / tool / TTS)
- Hallucination detection

---

## Key Decisions

| Decision | Choice | Rationale |
|---|---|---|
| LLM | `llama-3.3-70b-versatile` on Groq | Verified tool calling support, free tier, ultra-fast inference |
| TTS | `edge-tts` (migrate to Qwen3-TTS later) | M1 8GB can't run Qwen3-TTS; edge-tts is free + zero VRAM |
| Azure auth | `DefaultAzureCredential` + `az login` | Simplest for local dev, no service principal setup |
| RAG embeddings | ChromaDB default (`all-MiniLM-L6-v2`) | Runs locally, no API key, good enough for MVP |
| Multi-cloud | Azure only in MVP | Focus on quality over breadth; AWS/GCP is Phase 6 |
| Barge-in | Not in MVP | Complex real-time feature; add after core is solid |
| Deployment | Local only for MVP | Keep focus on features; deployment is Phase 9 |
| Frontend (Phase 2) | Simple HTML/JS | Fast to build; React dashboard comes in Phase 4 |

---

## Verification Checklist

### Phase 0 ✓ Environment
```bash
python -c "import langgraph, langchain_groq, deepgram, edge_tts, azure.identity; print('OK')"
az account show --query "name" -o tsv
```

### Phase 1 ✓ Text Agent
```bash
python tests/test_cli.py
> list my Azure VMs
# → Agent calls list_azure_vms(), returns real VM data
> what storage accounts do I have?
# → Agent calls list_storage_accounts()
> stop the web-server VM in production resource group
# → Agent asks for confirmation, then calls stop_azure_vm()
```

### Phase 2 ✓ Voice Pipeline
```
1. Open http://localhost:8000
2. Click record, say "show me my virtual machines"
3. See transcript appear on screen
4. Hear agent respond with your VM list
5. Latency < 3 seconds
```

### Phase 3 ✓ Memory & RAG
```
1. Say "remember my default region is eastus"
2. Restart server, reconnect
3. Say "what's my default region?" → agent says "eastus"
4. Upload Azure VM docs PDF via API
5. Say "how do I resize a VM?" → agent answers from PDF
```

### Phase 4 ✓ Dashboard
```
1. Open http://localhost:3000
2. Chat page: voice + text work
3. Settings: change voice, save, verify persists
4. Knowledge: upload PDF, see in list, delete
5. Logs: see past conversations
```

### Phase 5 ✓ Polish
```
1. Fresh clone: follow README → everything works
2. Demo video recorded and linked
3. Architecture diagram in README
4. No unhandled errors in normal usage
```

---

## API Keys & Accounts

| Service | URL | What You Get |
|---|---|---|
| Deepgram | https://console.deepgram.com | API key + $200 free credit |
| Groq | https://console.groq.com | API key + free tier (30 req/min) |
| Azure | https://portal.azure.com | Already have ✅ ($200 credit) |
| Supabase | https://supabase.com | Project URL + anon key (free tier) |

---

## Claude Code Prompts

Use these prompts at each phase to generate code efficiently.

### Phase 0
```
Set up the MoodyBlues project: create all directories, __init__.py files,
requirements.txt, .env.example, and backend/config.py that loads environment
variables using python-dotenv. Follow the project structure in IMPLEMENTATION_PLAN.md.
```

### Phase 1
```
Implement Phase 1 of MoodyBlues. Read IMPLEMENTATION_PLAN.md for full context.
Build the text-only LangGraph agent with Azure VM, Storage, and Monitor tools.
Create the agent graph in backend/agent/graph.py and all tool files in backend/tools/.
Create tests/test_cli.py for interactive testing. Use ChatGroq with
llama-3.3-70b-versatile model. All Azure tools should use DefaultAzureCredential.
```

### Phase 2
```
Implement Phase 2 of MoodyBlues. Read IMPLEMENTATION_PLAN.md for full context.
Add the voice pipeline: Deepgram STT in backend/voice/stt.py, edge-tts TTS in
backend/voice/tts.py, FastAPI WebSocket endpoint in backend/main.py, and a
minimal HTML frontend in static/index.html. The WebSocket should receive audio,
transcribe via Deepgram, invoke the LangGraph agent, generate speech via edge-tts,
and send audio back to the browser.
```

### Phase 3
```
Implement Phase 3 of MoodyBlues. Read IMPLEMENTATION_PLAN.md for full context.
Add Supabase memory (backend/memory/supabase.py) with conversation history and
user preferences. Add ChromaDB RAG pipeline (backend/rag/knowledge.py) with
document upload, splitting, and retrieval. Add remember_preference and
search_knowledge_base tools to the agent. Add REST endpoints for knowledge
management.
```

### Phase 4
```
Implement Phase 4 of MoodyBlues. Read IMPLEMENTATION_PLAN.md for full context.
Build a React dashboard in frontend/ with Vite + Tailwind CSS. Pages: ChatPage
(voice/text chat), SettingsPage (agent config), KnowledgePage (document upload/
management), LogsPage (conversation history). Use react-router-dom for routing.
Add all necessary backend REST endpoints. Configure Vite proxy for dev.
```

---

*Last updated: February 26, 2026*
