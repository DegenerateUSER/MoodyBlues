# MoodyBlues — High-Level Design (HLD)

## 1. System Overview

MoodyBlues is a **voice-controlled Azure infrastructure management assistant**. It bridges natural human speech and Azure cloud APIs through a pipeline of four main concerns:

1. **Voice I/O** — capture mic audio, detect speech boundaries, transcribe to text, and synthesize responses back to audio
2. **AI Agent** — understand the user's intent and decide which Azure tools to call (and in what order)
3. **Azure Integration** — execute real Azure SDK calls and return structured results
4. **Persistence** — remember user preferences and conversation history across browser sessions

---

## 2. High-Level Architecture Diagram

> **Viewing tip:** This diagram uses [Mermaid](https://mermaid.js.org/). It renders as a visual image on GitHub, GitLab, VS Code (with Mermaid extension), and Obsidian.

```mermaid
graph TB
    subgraph Browser["Browser (React + Vite)"]
        MIC[Microphone\nAudioWorklet]
        CHAT[Chat Page\nuseWebSocket hook]
        SETTINGS[Settings Page]
        KNOWLEDGE[Knowledge Page]
        LOGS[Logs Page]
        AUDIO_OUT[Audio Playback\nWeb Audio API]

        MIC -->|16kHz PCM + VAD events| CHAT
        CHAT -->|MP3 chunks| AUDIO_OUT
        SETTINGS -->|REST /api/settings| API_CLIENT
        KNOWLEDGE -->|REST /api/knowledge| API_CLIENT
        LOGS -->|REST /api/conversations| API_CLIENT
        API_CLIENT[Axios API Client]
    end

    subgraph Backend["FastAPI Backend (Python)"]
        WS[WebSocket Handler\n/ws]
        REST[REST Handlers\n/api/*]

        subgraph VoicePipeline["Voice Pipeline"]
            STT[Deepgram STT\nnova-2 model]
            AGENT[LangGraph Agent\nllama-3.3-70b]
            TTS[edge-tts\nNeural TTS]
        end

        subgraph Tools["Azure Tools"]
            VM_TOOLS[VM Tools\nlist / start / stop / details]
            STORAGE_TOOLS[Storage Tools\naccounts / containers / blobs]
            MONITOR_TOOLS[Monitor Tools\nCPU metrics]
            MEM_TOOLS[Memory & RAG Tools\nremember / recall / search]
        end

        WS --> STT
        STT -->|transcript| AGENT
        AGENT -->|tool calls| Tools
        AGENT -->|text response| TTS
        TTS -->|MP3 stream| WS
        REST --> SUPABASE_CLIENT
        REST --> CHROMA_CLIENT
    end

    CHAT <-->|WebSocket binary + JSON| WS
    API_CLIENT <-->|HTTP JSON| REST

    subgraph ExternalServices["External Services"]
        GROQ[Groq API\nllama-3.3-70b-versatile]
        DEEPGRAM[Deepgram API\nnova-2 STT]
        AZURE[Azure Cloud\nCompute / Storage / Monitor]
        SUPABASE[(Supabase\nPostgreSQL)]
        CHROMA[(ChromaDB\nlocal SQLite)]
    end

    AGENT <-->|LLM calls| GROQ
    STT <-->|audio API| DEEPGRAM
    Tools <-->|Azure SDK| AZURE
    SUPABASE_CLIENT[Supabase Client] <--> SUPABASE
    CHROMA_CLIENT[ChromaDB Client] <--> CHROMA
```

---

## 3. Component Responsibilities

### 3.1 Browser Layer

| Component | File | Responsibility |
|-----------|------|---------------|
| **AudioWorklet** | `static/audio-processor.js` | Runs in a dedicated audio thread. Resamples mic audio from 48 kHz to 16 kHz PCM. Performs energy-based VAD with EMA smoothing. Sends raw audio + VAD events to the main thread. |
| **useWebSocket hook** | `frontend/src/hooks/useWebSocket.js` | Manages the WebSocket connection lifecycle. Bridges AudioWorklet output to the WS binary stream. Receives MP3 chunks and decodes/plays them via the Web Audio API. Handles barge-in (interrupt mid-playback). |
| **Chat Page** | `frontend/src/pages/ChatPage.jsx` | Renders messages, status badges, mic toggle button, and text input. Consumes the `useWebSocket` hook. |
| **Settings Page** | `frontend/src/pages/SettingsPage.jsx` | Reads/writes agent settings via REST. Controls TTS voice, region defaults, system prompt, and enabled tools. |
| **Knowledge Page** | `frontend/src/pages/KnowledgePage.jsx` | Drag-and-drop file uploader. Lists indexed documents with delete controls. |
| **Logs Page** | `frontend/src/pages/LogsPage.jsx` | Paginated activity log with full-text search. |

### 3.2 Backend Layer

| Component | File | Responsibility |
|-----------|------|---------------|
| **FastAPI App** | `backend/main.py` | Serves static files, mounts REST routers, hosts the WebSocket endpoint. Manages per-connection state (audio buffer, conversation history, memory instance). |
| **Deepgram STT** | `backend/voice/stt.py` | Accepts raw PCM bytes, converts to WAV, calls Deepgram pre-recorded API. Retry logic for transient errors. Returns transcript string. |
| **LangGraph Agent** | `backend/agent/graph.py` | Defines the agent state graph. Binds all tools to the Groq LLM. Executes the `agent → tools → agent` loop until no more tool calls are needed. |
| **System Prompts** | `backend/agent/prompts.py` | Base system prompt and session-context template (preferences + history notes injected per turn). |
| **Azure VM Tools** | `backend/tools/azure_vm.py` | LangChain `@tool`-decorated functions wrapping `ComputeManagementClient`. |
| **Azure Storage Tools** | `backend/tools/azure_storage.py` | LangChain `@tool`-decorated functions wrapping `StorageManagementClient` and `BlobServiceClient`. |
| **Azure Monitor Tools** | `backend/tools/azure_monitor.py` | CPU metric query with formatted bar-chart output. |
| **Memory & RAG Tools** | `backend/tools/memory_rag.py` | `@tool` wrappers that call `SupabaseMemory` and `KnowledgeBase` from within the agent loop. |
| **edge-tts** | `backend/voice/tts.py` | Accepts text, streams MP3 chunks using Microsoft's neural TTS. No API key required. |
| **SupabaseMemory** | `backend/memory/supabase.py` | Per-session class. Manages `users`, `conversations`, and `user_preferences` tables. Loads recent history as LangChain message objects for context injection. |
| **KnowledgeBase** | `backend/rag/knowledge.py` | Manages ChromaDB collection. Handles file reading (PDF/TXT/MD), text splitting, embedding, and cosine similarity search. |

---

## 4. Technology Decision Rationale

| Decision | Choice | Why |
|----------|--------|-----|
| **LLM** | Groq `llama-3.3-70b-versatile` | Free tier with 30 req/min, 128K context window, 300+ tokens/sec throughput, native tool-calling support — ideal for a voice assistant where latency matters |
| **STT** | Deepgram `nova-2` | $200 free credit, industry-leading accuracy, supports real-time and batch modes, handles noisy environments well |
| **TTS** | `edge-tts` (Microsoft neural) | Completely free, no API key, 300+ natural neural voices, async MP3 streaming, runs on any machine with no GPU |
| **Agent Framework** | LangGraph + LangChain | First-class tool-calling support, streaming-ready, explicit state machine (easy to debug), compatible with all major LLMs |
| **Azure Auth** | `AzureCliCredential` | No service principal secrets to manage for local dev — developers just run `az login` once |
| **Embeddings** | `all-MiniLM-L6-v2` via ChromaDB default | Runs locally (no API key, no cost), small model (~22 MB), sufficient semantic quality for infrastructure documentation |
| **Memory DB** | Supabase PostgreSQL | Free tier, simple REST SDK, built-in full-text search with `tsvector`, hosted — no local database to manage |
| **Vector DB** | ChromaDB (local SQLite) | Zero external dependencies, fully persistent, free, production-upgradeable to Chroma Cloud |
| **Frontend** | React 19 + Vite | Fastest HMR dev loop, minimal boilerplate, large ecosystem |
| **CSS** | Tailwind CSS v4 + DaisyUI v5 | Rapid UI without custom CSS, prebuilt dark theme support, consistent component library |
| **Audio Processing** | Web Audio API + AudioWorklet | Runs audio capture in a dedicated off-main-thread worker, preventing UI jank during mic capture |

---

## 5. Module Interaction Summary

```
User speaks
    │
    ▼
[AudioWorklet] — resample + VAD → [useWebSocket] — PCM binary → [FastAPI WS]
                                                                      │
                                                              [Deepgram STT]
                                                                      │ transcript
                                                              [LangGraph Agent]
                                                               ├── [Azure VM Tools]    → Azure SDK
                                                               ├── [Storage Tools]     → Azure SDK
                                                               ├── [Monitor Tools]     → Azure SDK
                                                               └── [Memory/RAG Tools]  → Supabase / ChromaDB
                                                                      │ response text
                                                               [edge-tts TTS]
                                                                      │ MP3 stream
                                                        [FastAPI WS] → [useWebSocket] → [Web Audio API]
                                                                                              │
                                                                                         User hears response
```

---

## 6. Scalability Considerations (Future)

| Concern | Current | Future |
|---------|---------|--------|
| **LLM provider** | Groq (single provider) | Abstract behind `LLMProvider` interface; add OpenAI, Anthropic fallbacks |
| **STT provider** | Deepgram (pre-recorded) | Switch to Deepgram streaming for lower latency |
| **Deployment** | Local dev only | Docker + Azure Container Apps (Phase 9) |
| **Vector DB** | Local ChromaDB SQLite | Chroma Cloud or pgvector in Supabase |
| **Cloud support** | Azure only | AWS (boto3) + GCP (Phase 6) |
| **Observability** | Basic logging | Langfuse LLM tracing + OpenTelemetry (Phase 10) |
