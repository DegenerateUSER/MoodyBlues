"""
MoodyBlues — FastAPI application entry point.

Endpoints:
  GET  /                          → Serve the browser UI
  GET  /api/health                → Health check
  GET  /api/voices                → List available TTS voices
  GET  /api/tools                 → List available agent tools
  GET  /api/knowledge             → List indexed documents
  POST /api/knowledge/upload      → Upload a document to the knowledge base
  DELETE /api/knowledge/{doc_id}  → Delete a document from the knowledge base
  GET  /api/settings              → Read agent settings
  PUT  /api/settings              → Update agent settings
  GET  /api/conversations         → Paginated activity log with search
  WS   /ws                        → Voice/text conversation WebSocket
"""

import asyncio
import json
import logging
import struct
import math
import uuid
import tempfile
import os
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from supabase import create_client

from backend.config import settings
from backend.agent.graph import agent, ALL_TOOLS, set_session_context
from backend.agent.prompts import SYSTEM_PROMPT, SESSION_CONTEXT_TEMPLATE
from backend.voice.stt import transcribe_audio
from backend.voice.tts import synthesize_speech, list_voices
from backend.memory.supabase import SupabaseMemory
from backend.rag.knowledge import get_knowledge_base, SUPPORTED_EXTENSIONS
from backend.tools.memory_rag import set_active_memory

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("moodyblues")

app = FastAPI(title="MoodyBlues", version="0.2.0")

# Serve static files (JS, CSS, etc.)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Supabase client for settings / activity_log tables
# Validate connection at startup
_supabase = None
_supabase_available = False

try:
    if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
        logger.warning("Supabase credentials not configured - memory features disabled")
    else:
        _supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        # Test connection
        _supabase.table("users").select("id").limit(1).execute()
        _supabase_available = True
        logger.info("✓ Supabase connection established")
except Exception as e:
    logger.error(f"✗ Supabase connection failed: {e}")
    logger.error("  → Memory and conversation history features will be disabled")
    logger.error(f"  → Check SUPABASE_URL in .env: {settings.SUPABASE_URL[:40]}...")
    _supabase = None
    _supabase_available = False


class SettingsPayload(BaseModel):
    tts_voice: str = ""
    default_region: str = ""
    default_resource_group: str = ""
    system_prompt: str = ""
    enabled_tools: list[str] = []


async def _log_activity(
    session_id: str,
    role: str,
    content: str,
    tool_name: str | None = None,
    metadata: dict | None = None,
) -> None:
    """Insert a row into activity_log (fire-and-forget, errors logged)."""
    if not _supabase_available or not _supabase:
        return  # Silently skip if Supabase is not available

    try:
        _supabase.table("activity_log").insert({
            "session_id": session_id,
            "role": role,
            "content": content,
            "tool_name": tool_name,
            "metadata": metadata or {},
        }).execute()
    except Exception as e:
        # Only log once per session to avoid spam
        if not hasattr(_log_activity, '_error_logged'):
            logger.warning(f"Activity logging disabled due to connection error: {e}")
            _log_activity._error_logged = True


# ──────────────────────────── REST Endpoints ────────────────────────────


@app.get("/")
async def index():
    """Serve the main browser UI."""
    return FileResponse("static/index.html")


@app.get("/api/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok", "version": "0.2.0"}


@app.get("/api/voices")
async def get_voices():
    """List available edge-tts voices."""
    voices = await list_voices("en")
    return {"voices": voices, "current": settings.TTS_VOICE}


@app.get("/api/tools")
async def get_tools():
    """List available agent tools."""
    tools_info = []
    for tool in ALL_TOOLS:
        tools_info.append({
            "name": tool.name,
            "description": tool.description,
        })
    return {"tools": tools_info}


# ──────────────────────────── Knowledge Base Endpoints ────────────────────────────


@app.get("/api/knowledge")
async def list_knowledge():
    """List all indexed documents in the knowledge base."""
    kb = get_knowledge_base()
    stats = kb.get_stats()
    return stats


@app.post("/api/knowledge/upload")
async def upload_knowledge(file: UploadFile = File(...)):
    """Upload a document to the knowledge base.

    Supports PDF, TXT, and MD files.
    """
    filename = file.filename or "uploaded_file"
    ext = Path(filename).suffix.lower()

    if ext not in SUPPORTED_EXTENSIONS:
        return JSONResponse(
            status_code=400,
            content={
                "error": f"Unsupported file type: {ext}. "
                f"Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
            },
        )

    # Read file content
    content = await file.read()
    if not content:
        return JSONResponse(
            status_code=400,
            content={"error": "Uploaded file is empty"},
        )

    # Save to temp file for processing (PDF needs a file path)
    tmp_dir = tempfile.mkdtemp()
    tmp_path = os.path.join(tmp_dir, filename)
    try:
        with open(tmp_path, "wb") as f:
            f.write(content)

        kb = get_knowledge_base()
        # Run blocking ChromaDB operation in thread pool to avoid blocking event loop
        loop = asyncio.get_event_loop()
        doc_id = await loop.run_in_executor(
            None,
            partial(kb.upload_document, tmp_path, metadata={"uploaded_name": filename}),
        )

        return {
            "doc_id": doc_id,
            "filename": filename,
            "size_bytes": len(content),
            "message": f"Document '{filename}' indexed successfully.",
        }

    except Exception as e:
        logger.error(f"Upload failed: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": str(e)},
        )
    finally:
        # Clean up temp file
        try:
            os.remove(tmp_path)
            os.rmdir(tmp_dir)
        except OSError:
            pass


@app.delete("/api/knowledge/{doc_id}")
async def delete_knowledge(doc_id: str):
    """Delete a document from the knowledge base."""
    kb = get_knowledge_base()
    deleted = kb.delete_document(doc_id)

    if deleted:
        return {"message": f"Document {doc_id} deleted."}
    else:
        return JSONResponse(
            status_code=404,
            content={"error": f"Document {doc_id} not found."},
        )


# ──────────────────────────── Settings Endpoints ────────────────────────────


@app.get("/api/settings")
async def get_settings_endpoint():
    """Read all agent settings and return as a flat JSON object."""
    if not _supabase_available or not _supabase:
        return JSONResponse(
            status_code=503,
            content={"error": "Supabase connection unavailable - settings feature disabled"}
        )

    try:
        result = _supabase.table("agent_settings").select("key, value").execute()
        out: dict = {}
        for row in result.data:
            key = row["key"]
            val = row["value"]
            # enabled_tools is stored as JSON list string
            if key == "enabled_tools":
                try:
                    out[key] = json.loads(val) if val else []
                except json.JSONDecodeError:
                    out[key] = []
            else:
                out[key] = val
        return out
    except Exception as e:
        logger.error(f"Failed to read settings: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.put("/api/settings")
async def update_settings_endpoint(payload: SettingsPayload):
    """Upsert agent settings from the dashboard."""
    if not _supabase_available or not _supabase:
        return JSONResponse(
            status_code=503,
            content={"error": "Supabase connection unavailable - settings feature disabled"}
        )

    try:
        items = payload.model_dump()
        for key, value in items.items():
            store_value = json.dumps(value) if key == "enabled_tools" else str(value)
            _supabase.table("agent_settings").upsert(
                {
                    "key": key,
                    "value": store_value,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                on_conflict="key",
            ).execute()
        return {"message": "Settings saved."}
    except Exception as e:
        logger.error(f"Failed to save settings: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


# ──────────────────────────── Conversation Logs Endpoints ────────────────────────────


@app.get("/api/conversations")
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = Query(None),
):
    """Return paginated activity log entries with optional full-text search."""
    if not _supabase_available or not _supabase:
        return JSONResponse(
            status_code=503,
            content={"error": "Supabase connection unavailable - conversation logs feature disabled"}
        )

    try:
        offset = (page - 1) * page_size
        query = _supabase.table("activity_log").select("*", count="exact")

        if search:
            # Supabase full-text search via the GIN index
            query = query.text_search("content", search, config="english")

        query = query.order("created_at", desc=True)
        query = query.range(offset, offset + page_size - 1)

        result = query.execute()
        total = result.count or 0
        has_more = (offset + page_size) < total

        return {
            "conversations": result.data,
            "has_more": has_more,
            "total": total,
            "page": page,
        }
    except Exception as e:
        logger.error(f"Failed to list conversations: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


# ──────────────────────────── WebSocket Endpoint ────────────────────────────


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """Main voice/text conversation WebSocket.

    Protocol:
      Browser → Server:
        - Binary frame: raw PCM audio (16kHz, mono, 16-bit signed LE)
        - Text JSON: {"type": "text", "text": "..."} — text command
        - Text JSON: {"type": "audio_end"} — VAD detected end of speech

      Server → Browser:
        - Text JSON: {"type": "status", "status": "listening|processing|speaking"}
        - Text JSON: {"type": "transcript", "text": "..."}
        - Text JSON: {"type": "response", "text": "..."}
        - Text JSON: {"type": "audio_start"}
        - Binary frame: MP3 audio chunks
        - Text JSON: {"type": "audio_end"}
        - Text JSON: {"type": "error", "message": "..."}
    """
    await ws.accept()
    logger.info("WebSocket connected")

    # Per-connection state
    audio_buffer = bytearray()
    conversation_messages: list = []
    interrupted = False  # flag to signal barge-in
    memory: SupabaseMemory | None = None

    # Max audio buffer: 30 seconds @ 16kHz mono 16-bit = 960,000 bytes
    MAX_AUDIO_BUFFER = 960_000

    # ── Initialize persistent memory ──
    # Session ID from query param or generate a new one
    session_id = ws.query_params.get("session_id", str(uuid.uuid4()))

    if _supabase_available:
        try:
            memory = SupabaseMemory(session_id)
            await memory.initialize()

            # Set the active memory so tools can access it
            set_active_memory(memory)

            # Load preferences and inject into conversation context
            prefs = await memory.get_all_preferences()
            prefs_text = memory.format_preferences_for_prompt(prefs)
            conv_count = await memory.get_conversation_count()
            history_note = (
                f"This user has {conv_count} previous messages in their conversation history."
                if conv_count > 0
                else "This is a new user with no conversation history."
            )

            # Load recent conversation history for context continuity
            if conv_count > 0:
                recent_msgs = await memory.get_recent_conversations(limit=10)
                if recent_msgs:
                    conversation_messages.extend(recent_msgs)
                    logger.info(f"Loaded {len(recent_msgs)} messages from history")

            logger.info(
                f"Memory initialized: session={session_id}, "
                f"prefs={len(prefs)}, history={conv_count}"
            )

            # Set session context for the agent's system prompt
            if prefs_text or history_note:
                ctx = SESSION_CONTEXT_TEMPLATE.format(
                    preferences=prefs_text, history_note=history_note
                )
                set_session_context(ctx)

        except Exception as e:
            logger.warning(f"Memory init failed (non-fatal): {e}")
            memory = None
            set_session_context("")
    else:
        logger.info("Supabase unavailable - running without persistent memory")
        set_session_context("")

    async def send_json(data: dict):
        await ws.send_text(json.dumps(data))

    async def process_text(text: str):
        """Process a text command through the agent and send response."""
        nonlocal interrupted
        if not text.strip():
            return

        logger.info(f"Processing: {text}")
        interrupted = False
        await send_json({"type": "status", "status": "processing"})

        # Store user message in persistent memory
        if memory:
            await memory.add_message("user", text)
            # Ensure tools can access the current session's memory
            set_active_memory(memory)

        # Log to activity_log table
        await _log_activity(session_id, "user", text)

        # Add user message and invoke agent
        conversation_messages.append(HumanMessage(content=text))

        try:
            result = await asyncio.to_thread(
                agent.invoke, {"messages": conversation_messages}
            )

            # Check if interrupted during agent processing
            if interrupted:
                logger.info("Response interrupted by user")
                # Still update conversation history so context isn't lost
                conversation_messages.clear()
                conversation_messages.extend(result["messages"])
                return

            # Extract the final AI response
            ai_response = ""
            for msg in result["messages"]:
                if (
                    msg.type == "ai"
                    and msg.content
                    and not getattr(msg, "tool_calls", None)
                ):
                    ai_response = msg.content
                # Log tool calls to activity_log
                if msg.type == "tool" and msg.content:
                    tool_name = getattr(msg, "name", None)
                    await _log_activity(
                        session_id, "tool", msg.content, tool_name=tool_name,
                    )

            # Update conversation history
            conversation_messages.clear()
            conversation_messages.extend(result["messages"])

            if ai_response and not interrupted:
                # Store assistant response in persistent memory
                if memory:
                    await memory.add_message("assistant", ai_response)

                # Log to activity_log table
                await _log_activity(session_id, "assistant", ai_response)

                # Send response text
                await send_json({"type": "response", "text": ai_response})

                # Generate and send TTS audio
                await send_json({"type": "status", "status": "speaking"})
                await send_json({"type": "audio_start"})

                try:
                    if not interrupted:
                        audio_bytes = await synthesize_speech(ai_response)
                        if audio_bytes and not interrupted:
                            chunk_size = 16384  # 16KB chunks
                            for i in range(0, len(audio_bytes), chunk_size):
                                if interrupted:
                                    break
                                await ws.send_bytes(audio_bytes[i : i + chunk_size])
                except Exception as e:
                    logger.error(f"TTS error: {e}")

                await send_json({"type": "audio_end"})
            elif not interrupted:
                await send_json({
                    "type": "error",
                    "message": "Agent did not produce a response.",
                })

        except Exception as e:
            logger.error(f"Agent error: {e}")
            # Remove the failed message
            if conversation_messages:
                conversation_messages.pop()
            if not interrupted:
                await send_json({"type": "error", "message": str(e)})

        if not interrupted:
            await send_json({"type": "status", "status": "listening"})

    try:
        while True:
            message = await ws.receive()

            if message["type"] == "websocket.receive":
                if "bytes" in message and message["bytes"]:
                    # Binary frame: accumulate PCM audio (with size limit)
                    incoming = message["bytes"]
                    if len(audio_buffer) + len(incoming) <= MAX_AUDIO_BUFFER:
                        audio_buffer.extend(incoming)
                    else:
                        # Buffer full — drop oldest data to make room
                        overflow = (len(audio_buffer) + len(incoming)) - MAX_AUDIO_BUFFER
                        del audio_buffer[:overflow]
                        audio_buffer.extend(incoming)

                elif "text" in message and message["text"]:
                    data = json.loads(message["text"])
                    msg_type = data.get("type", "")

                    if msg_type == "text":
                        # Text command — process directly
                        await process_text(data.get("text", ""))

                    elif msg_type == "interrupt":
                        # Barge-in: user started speaking during response
                        logger.info("User interrupted — clearing audio buffer")
                        interrupted = True
                        audio_buffer.clear()

                    elif msg_type == "audio_end":
                        # VAD triggered — transcribe accumulated audio
                        buf_len = len(audio_buffer)
                        duration_sec = buf_len / (16000 * 2)  # 16kHz, 16-bit mono
                        logger.info(
                            f"audio_end received — buffer {buf_len} bytes "
                            f"({duration_sec:.1f}s of audio)"
                        )
                        if buf_len > 0:
                            await send_json({
                                "type": "status",
                                "status": "processing",
                            })

                            # Take a snapshot and clear immediately
                            audio_snapshot = bytes(audio_buffer)
                            audio_buffer.clear()
                            interrupted = False

                            # Audio diagnostics
                            n_samples = len(audio_snapshot) // 2
                            if n_samples > 0:
                                samples = struct.unpack(f"<{n_samples}h", audio_snapshot)
                                max_amp = max(abs(s) for s in samples)
                                rms = math.sqrt(sum(s * s for s in samples) / n_samples)
                                logger.info(
                                    f"Audio stats: {n_samples} samples, "
                                    f"max_amp={max_amp}, rms={rms:.1f}, "
                                    f"max_pct={max_amp/32768*100:.1f}%"
                                )

                            try:
                                transcript = await asyncio.to_thread(
                                    transcribe_audio, audio_snapshot
                                )

                                if transcript:
                                    await send_json({
                                        "type": "transcript",
                                        "text": transcript,
                                    })
                                    await process_text(transcript)
                                else:
                                    logger.info("No speech detected in audio")
                                    await send_json({
                                        "type": "status",
                                        "status": "listening",
                                    })
                            except Exception as e:
                                logger.error(f"STT error: {e}")
                                await send_json({
                                    "type": "error",
                                    "message": f"Transcription failed. Please try again.",
                                })
                                await send_json({
                                    "type": "status",
                                    "status": "listening",
                                })
                        else:
                            await send_json({
                                "type": "status",
                                "status": "listening",
                            })

                    elif msg_type == "clear":
                        # Reset conversation
                        conversation_messages.clear()
                        await send_json({
                            "type": "status",
                            "status": "listening",
                        })

            elif message["type"] == "websocket.disconnect":
                break

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        logger.info("WebSocket connection closed")


# ──────────────────────────── Entry Point ────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
    )
