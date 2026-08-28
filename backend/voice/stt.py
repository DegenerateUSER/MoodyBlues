"""
MoodyBlues — Speech-to-Text handler using Deepgram.

Uses Deepgram's pre-recorded (REST) API for transcription.
The browser handles VAD (voice activity detection) and sends complete
audio buffers when the user stops speaking.
"""

import io
import logging
import secrets
import threading
import time
import wave

from deepgram import DeepgramClient

from backend.config import settings

logger = logging.getLogger(__name__)

# Singleton Deepgram client
_client: DeepgramClient | None = None
_client_lock = threading.Lock()

# Retry settings
MAX_RETRIES = 2
RETRY_DELAY = 0.5  # seconds


def _get_client() -> DeepgramClient:
    """Get or create the Deepgram client."""
    global _client
    if not settings.DEEPGRAM_API_KEY:
        raise RuntimeError("Deepgram is not configured")
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = DeepgramClient(api_key=settings.DEEPGRAM_API_KEY)
    return _client


def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw PCM (16-bit signed LE) in a WAV header.

    Deepgram's pre-recorded API auto-detects format from WAV headers,
    which avoids needing to specify sample_rate separately.
    """
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit = 2 bytes
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def transcribe_audio(
    audio_bytes: bytes,
    sample_rate: int = 16000,
) -> str:
    """Transcribe audio bytes using Deepgram's pre-recorded API.

    Includes retry logic to handle transient 'Server disconnected' errors.

    Args:
        audio_bytes: Raw PCM audio bytes (16-bit signed LE, mono).
        sample_rate: Sample rate in Hz.

    Returns:
        Transcribed text, or empty string if no speech detected.
    """
    global _client
    if not audio_bytes:
        return ""

    # Minimum audio length check: at least 0.1s of audio (3,200 bytes @ 16kHz 16-bit mono)
    if len(audio_bytes) < 3200:
        logger.info(f"Audio too short ({len(audio_bytes)} bytes), skipping transcription")
        return ""

    client = _get_client()

    # Wrap PCM in WAV header so Deepgram can auto-detect format
    wav_bytes = _pcm_to_wav(audio_bytes, sample_rate)

    duration_sec = len(audio_bytes) / (sample_rate * 2)  # 2 bytes per sample
    logger.info(f"Transcribing {duration_sec:.1f}s of audio ({len(audio_bytes)} bytes)")

    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = client.listen.v1.media.transcribe_file(
                request=wav_bytes,
                model=settings.DEEPGRAM_MODEL,
                language=settings.DEEPGRAM_LANGUAGE,
                punctuate=True,
                smart_format=True,
            )

            # Extract transcript from response
            try:
                channels = response.results.channels
                if channels and channels[0].alternatives:
                    transcript = channels[0].alternatives[0].transcript
                    return transcript.strip()
            except (AttributeError, IndexError):
                pass

            return ""

        except Exception as e:
            last_error = e
            error_msg = str(e).casefold()
            status_code = getattr(e, "status_code", None)
            is_transient = status_code in {408, 429, 500, 502, 503, 504} or any(
                kw in error_msg for kw in ["disconnect", "timeout", "connection", "reset", "eof"]
            )

            if is_transient and attempt < MAX_RETRIES:
                max_delay_ms = int(RETRY_DELAY * (2**attempt) * 1000)
                wait = secrets.randbelow(max_delay_ms + 1) / 1000
                logger.warning(
                    f"Deepgram transient error (attempt {attempt + 1}/{MAX_RETRIES + 1}): {e}. "
                    f"Retrying in {wait}s..."
                )
                time.sleep(wait)
                # Re-create client in case connection pool is stale
                with _client_lock:
                    _client = None
                client = _get_client()
            else:
                break

    raise RuntimeError(
        f"Deepgram transcription failed after {MAX_RETRIES + 1} attempts: {last_error}"
    )
