import io
import wave

from backend.voice.stt import _pcm_to_wav, transcribe_audio


def test_pcm_wav_header_matches_wire_protocol():
    pcm = b"\x00\x00" * 320
    encoded = _pcm_to_wav(pcm)
    with wave.open(io.BytesIO(encoded), "rb") as stream:
        assert stream.getframerate() == 16_000
        assert stream.getnchannels() == 1
        assert stream.getsampwidth() == 2
        assert stream.readframes(320) == pcm


def test_too_short_audio_does_not_call_external_service():
    assert transcribe_audio(b"\x00\x00" * 100) == ""
