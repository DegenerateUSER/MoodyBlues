"""
MoodyBlues configuration — loads environment variables from .env file.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root (two levels up from this file)
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path)


class Settings:
    """Application settings loaded from environment variables."""

    # --- Deepgram (STT) ---
    DEEPGRAM_API_KEY: str = os.getenv("DEEPGRAM_API_KEY", "")

    # --- Groq (LLM) ---
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = "llama-3.3-70b-versatile"

    # --- Azure ---
    AZURE_SUBSCRIPTION_ID: str = os.getenv("AZURE_SUBSCRIPTION_ID", "")
    # Use AzureCliCredential (run `az login` first)
    # DefaultAzureCredential has a known issue with empty CLI output on macOS
    AZURE_AUTH_METHOD: str = "cli"  # "cli" or "default"

    # --- Supabase (Memory — needed from Phase 3) ---
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY", "")

    # --- TTS ---
    TTS_VOICE: str = "en-US-AriaNeural"  # edge-tts voice

    # --- Deepgram STT ---
    DEEPGRAM_MODEL: str = "nova-2"
    DEEPGRAM_LANGUAGE: str = "en"

    # --- Server ---
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    def get_azure_credential(self):
        """Get the appropriate Azure credential based on config."""
        if self.AZURE_AUTH_METHOD == "cli":
            from azure.identity import AzureCliCredential
            return AzureCliCredential()
        else:
            from azure.identity import DefaultAzureCredential
            return DefaultAzureCredential()

    def validate_phase0(self) -> list[str]:
        """Check that required keys for Phase 0-1 are present."""
        errors = []
        if not self.DEEPGRAM_API_KEY:
            errors.append("DEEPGRAM_API_KEY is not set")
        if not self.GROQ_API_KEY:
            errors.append("GROQ_API_KEY is not set")
        if not self.AZURE_SUBSCRIPTION_ID:
            errors.append("AZURE_SUBSCRIPTION_ID is not set")
        return errors

    def validate_phase3(self) -> list[str]:
        """Check that Supabase keys are present (needed from Phase 3)."""
        errors = self.validate_phase0()
        if not self.SUPABASE_URL:
            errors.append("SUPABASE_URL is not set")
        if not self.SUPABASE_KEY:
            errors.append("SUPABASE_KEY is not set")
        return errors


# Singleton instance
settings = Settings()
