"""
MoodyBlues — Text-to-Speech handler using edge-tts.

edge-tts is free, requires no API key, and uses Microsoft's neural voices.
It outputs MP3 audio that can be played directly in the browser.
"""

import io

import edge_tts

from backend.config import settings


async def synthesize_speech(text: str, voice: str | None = None) -> bytes:
    """Convert text to speech and return complete MP3 audio bytes.

    Args:
        text: The text to speak.
        voice: Optional voice name override. Defaults to config TTS_VOICE.

    Returns:
        MP3 audio as bytes.
    """
    voice = voice or settings.TTS_VOICE
    communicate = edge_tts.Communicate(text, voice)

    buffer = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buffer.write(chunk["data"])

    return buffer.getvalue()


async def stream_speech(text: str, voice: str | None = None):
    """Yield MP3 audio chunks as they are generated (async generator).

    Useful for streaming audio to the client over WebSocket in real-time
    instead of waiting for the full synthesis to complete.

    Args:
        text: The text to speak.
        voice: Optional voice name override. Defaults to config TTS_VOICE.

    Yields:
        bytes: MP3 audio chunks.
    """
    voice = voice or settings.TTS_VOICE
    communicate = edge_tts.Communicate(text, voice)

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            yield chunk["data"]


async def list_voices(language: str = "en") -> list[dict]:
    """List available edge-tts voices filtered by language.

    Args:
        language: Language code prefix to filter by (e.g., "en", "es").

    Returns:
        List of dictionaries with name, gender, and locale.
    """
    all_voices = await edge_tts.list_voices()
    filtered = [
        {
            "name": v["ShortName"],
            "gender": v["Gender"],
            "locale": v["Locale"],
        }
        for v in all_voices
        if v["Locale"].startswith(language)
    ]
    return sorted(filtered, key=lambda voice: (voice["locale"], voice["name"]))
