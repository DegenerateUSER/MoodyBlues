# MoodyBlues — Data Flow Diagrams (DFD)

> **Viewing tip:** All diagrams use [Mermaid](https://mermaid.js.org/) syntax and render as visual images on GitHub, GitLab, VS Code (Mermaid extension), and Obsidian.

---

## Level 0 — Context Diagram

The Level 0 DFD shows MoodyBlues as a single black-box system with its external actors and the data that flows between them.

```mermaid
flowchart LR
    USER([👤 User\nBrowser])
    AZURE([☁️ Azure Cloud\nCompute / Storage / Monitor])
    GROQ([🤖 Groq API\nllama-3.3-70b])
    DEEPGRAM([🎤 Deepgram API\nnova-2 STT])
    SUPABASE([🗄️ Supabase\nPostgreSQL])
    CHROMADB([🔍 ChromaDB\nLocal Vector Store])

    SYSTEM[["🎙️ MoodyBlues\nVoice AI Assistant"]]

    USER -- "voice / text commands" --> SYSTEM
    SYSTEM -- "spoken / text responses" --> USER

    SYSTEM -- "Azure SDK calls\n(VM, Storage, Monitor)" --> AZURE
    AZURE -- "resource data\n(VMs, blobs, metrics)" --> SYSTEM

    SYSTEM -- "LLM inference requests\n(text + tools)" --> GROQ
    GROQ -- "agent decisions\n+ tool call results" --> SYSTEM

    SYSTEM -- "audio data\n(16kHz PCM)" --> DEEPGRAM
    DEEPGRAM -- "transcript text" --> SYSTEM

    SYSTEM -- "conversation history\n+ preferences" --> SUPABASE
    SUPABASE -- "stored messages\n+ user prefs" --> SYSTEM

    SYSTEM -- "document chunks\n+ query vectors" --> CHROMADB
    CHROMADB -- "relevant doc chunks\n(similarity search)" --> SYSTEM
```

---

## Level 1 — Main Process Diagram

The Level 1 DFD breaks MoodyBlues into its five main internal processes and shows the data stores and external interfaces.

```mermaid
flowchart TB
    USER([👤 User])

    subgraph D1["D1: Supabase DB"]
        CONV[(conversations)]
        PREFS[(user_preferences)]
        SETTINGS[(agent_settings)]
        ACTIVITY[(activity_log)]
    end

    subgraph D2["D2: ChromaDB"]
        VECTORS[(moodyblues_knowledge\nvector collection)]
    end

    P1["P1\nVoice Capture\n& VAD\n(Browser)"]
    P2["P2\nSpeech-to-Text\n(Deepgram)"]
    P3["P3\nAI Agent\n(LangGraph + Groq)"]
    P4["P4\nAzure Tool\nExecution"]
    P5["P5\nText-to-Speech\n(edge-tts)"]

    AZURE([☁️ Azure Cloud])
    GROQ([🤖 Groq API])
    DEEPGRAM([🎤 Deepgram])

    %% Voice input flow
    USER -- "microphone audio\n(48kHz)" --> P1
    P1 -- "16kHz PCM +\nVAD speech_end" --> P2
    P2 -- "transcript text" --> P3

    %% Text input flow (alternative)
    USER -- "typed text" --> P3

    %% Agent loop
    P3 <-- "LLM inference\n(intent + tool calls)" --> GROQ
    P3 -- "tool call request\n(function + args)" --> P4
    P4 -- "tool result\n(formatted string)" --> P3

    %% Azure calls
    P4 -- "SDK request\n(VM, Storage, Monitor)" --> AZURE
    AZURE -- "resource data" --> P4

    %% Memory read/write
    P3 -- "store message" --> CONV
    CONV -- "recent history\n(last 20 msgs)" --> P3
    P3 -- "set/get preference" --> PREFS
    PREFS -- "user preferences" --> P3
    P3 -- "search query" --> VECTORS
    VECTORS -- "relevant doc chunks" --> P3

    %% Settings
    SETTINGS -- "voice, region,\nsystem prompt" --> P3

    %% Response flow
    P3 -- "response text" --> P5
    P5 -- "MP3 audio stream" --> USER
    P3 -- "response text" --> USER

    %% Logging
    P3 -- "activity record" --> ACTIVITY

    %% Document upload (separate flow)
    USER -- "upload PDF/TXT/MD\n(REST API)" --> VECTORS
```

---

## Level 2 — Voice Pipeline (Detailed)

The Level 2 DFD zooms into **Process 1 (Voice Capture)** and **Process 2 (STT)** to show the detailed audio processing pipeline in the browser and backend.

```mermaid
flowchart TB
    MIC([🎤 Microphone\nHardware])

    subgraph Browser["Browser — AudioWorklet Thread"]
        P1_1["P1.1\ngetUserMedia()\nMic Permission"]
        P1_2["P1.2\nAudio Resampling\n48kHz → 16kHz\n(linear interpolation)"]
        P1_3["P1.3\nEnergy VAD\nRMS + EMA\nsmoothing"]
        P1_4["P1.4\nPre-roll Buffer\n(capture before\nspeech detected)"]
    end

    subgraph MainThread["Browser — Main Thread (React)"]
        P1_5["P1.5\nWebSocket\nBinary Send\n(PCM frames)"]
        P1_6["P1.6\nInterrupt Handler\n(barge-in logic)"]
    end

    subgraph Backend["FastAPI Backend"]
        P2_1["P2.1\nAudio Buffer\nAccumulation"]
        P2_2["P2.2\nPCM → WAV\nConversion"]
        P2_3["P2.3\nDeepgram API Call\nnova-2 model\npunctuate + smart_format"]
        P2_4["P2.4\nRetry Logic\n(up to 2 retries\non transient errors)"]
        P2_5["P2.5\nMin Duration Check\n(≥ 0.1 sec of audio)"]
    end

    DEEPGRAM([🎤 Deepgram\nAPI])

    MIC -- "raw audio\n(float32 48kHz)" --> P1_1
    P1_1 -- "MediaStream" --> P1_2
    P1_2 -- "16kHz Int16 PCM\n(downsampled)" --> P1_3
    P1_3 -- "VAD: speech_start\nthreshold=0.008 RMS" --> P1_4
    P1_4 -- "pre-roll + live PCM\nafter speech detected" --> P1_5
    P1_3 -- "VAD: speech_end\n(1.5s silence timeout)" --> P1_5
    P1_5 -- "audio_end JSON\nmessage" --> Backend
    P1_5 -- "binary PCM frames\nover WebSocket" --> P2_1

    P2_1 -- "accumulated\naudio bytes" --> P2_5
    P2_5 -- "audio ≥ 0.1s" --> P2_2
    P2_5 -- "audio too short\n→ skip" --> Backend
    P2_2 -- "WAV bytes\n(with header)" --> P2_3
    P2_3 <-- "HTTP POST\naudio/wav" --> DEEPGRAM
    DEEPGRAM -- "transcript JSON" --> P2_4
    P2_4 -- "transcript string\nor retry" --> Backend

    %% Barge-in
    MIC -- "new speech detected\nwhile agent speaking" --> P1_6
    P1_6 -- "interrupt JSON\nmessage" --> Backend
    Backend -- "stop TTS playback\n+ new audio_end" --> Backend
```

---

## Level 2 — RAG Document Upload (Detailed)

The Level 2 DFD for **document ingestion** into the knowledge base.

```mermaid
flowchart LR
    USER([👤 User])

    subgraph Frontend["Browser (Knowledge Page)"]
        P_UPLOAD["P1\nDrag & Drop\nFile Picker"]
        P_POST["P2\nPOST /api/knowledge/upload\nmultipart/form-data"]
    end

    subgraph Backend["FastAPI Backend"]
        P_SAVE["P3\nSave to temp\nfile on disk"]
        P_READ["P4\nRead File\n(.pdf → PyPDF2\n.txt/.md → plain text)"]
        P_SPLIT["P5\nRecursiveCharacterTextSplitter\nchunk_size=1000\noverlap=200"]
        P_EMBED["P6\nChromaDB default\nembedding function\nall-MiniLM-L6-v2 (local)"]
        P_STORE["P7\nStore chunks +\nmetadata in\nChromaDB collection"]
        P_RESP["P8\nReturn doc_id\n+ chunk count"]
    end

    CHROMA[(🔍 ChromaDB\nmoodyblues_knowledge)]

    USER -- "PDF / TXT / MD\nfile" --> P_UPLOAD
    P_UPLOAD -- "file bytes\n+ filename" --> P_POST
    P_POST -- "multipart upload" --> P_SAVE
    P_SAVE -- "temp file path" --> P_READ
    P_READ -- "raw text string" --> P_SPLIT
    P_SPLIT -- "text chunks\n(array of strings)" --> P_EMBED
    P_EMBED -- "chunk + vector\n+ metadata" --> P_STORE
    P_STORE -- "upsert" --> CHROMA
    P_STORE -- "doc_id, chunk_count" --> P_RESP
    P_RESP -- "JSON response\n200 OK" --> USER
```

---

## Summary of Data Stores

| Store | Technology | What It Holds |
|-------|-----------|---------------|
| **D1: conversations** | Supabase PostgreSQL | All user and assistant messages, per session |
| **D1: user_preferences** | Supabase PostgreSQL | Key-value preferences (region, resource group, etc.) |
| **D1: agent_settings** | Supabase PostgreSQL | Dashboard-configurable agent settings (voice, prompt, etc.) |
| **D1: activity_log** | Supabase PostgreSQL | Full audit trail with metadata and full-text search index |
| **D2: ChromaDB** | Local SQLite (ChromaDB) | Embedded document chunks with cosine similarity index |

## Summary of External Interfaces

| Interface | Protocol | Direction | Data |
|-----------|----------|-----------|------|
| User ↔ Frontend | WebSocket (binary + JSON) | Bidirectional | PCM audio in, MP3 audio out, JSON messages |
| User ↔ Frontend | HTTP REST | Bidirectional | Settings, knowledge, logs |
| Backend ↔ Deepgram | HTTPS REST | Out / In | WAV audio → transcript text |
| Backend ↔ Groq | HTTPS REST | Out / In | Chat messages + tool schemas → tool calls + text |
| Backend ↔ Azure | Azure SDK (HTTPS) | Out / In | Resource queries → VM / storage / metric data |
| Backend ↔ Supabase | HTTPS REST (supabase-py) | Out / In | SQL queries → rows |
| Backend ↔ ChromaDB | Local Python API | Out / In | Chunks → vectors → similarity results |
