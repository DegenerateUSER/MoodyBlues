"""Environment-backed application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.lower() in {"1", "true", "yes", "on"}


def _csv(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(value.strip() for value in os.getenv(name, default).split(",") if value.strip())


@dataclass(frozen=True, slots=True)
class Settings:
    """Validated settings. Production defaults fail closed."""

    ENVIRONMENT: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    APP_VERSION: str = field(default_factory=lambda: os.getenv("APP_VERSION", "1.0.0"))
    BUILD_SHA: str = field(default_factory=lambda: os.getenv("BUILD_SHA", "dev"))
    LOG_LEVEL: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    HOST: str = field(default_factory=lambda: os.getenv("HOST", "127.0.0.1"))
    PORT: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    ALLOWED_ORIGINS: tuple[str, ...] = field(
        default_factory=lambda: _csv(
            "ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        )
    )
    ALLOWED_HOSTS: tuple[str, ...] = field(
        default_factory=lambda: _csv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
    )

    SUPABASE_URL: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").rstrip("/"))
    SUPABASE_SERVICE_ROLE_KEY: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    )
    OIDC_ISSUER: str = field(default_factory=lambda: os.getenv("OIDC_ISSUER", ""))
    OIDC_AUDIENCE: str = field(default_factory=lambda: os.getenv("OIDC_AUDIENCE", "authenticated"))
    OIDC_JWKS_URL: str = field(default_factory=lambda: os.getenv("OIDC_JWKS_URL", ""))
    OIDC_ALGORITHMS: tuple[str, ...] = field(
        default_factory=lambda: _csv("OIDC_ALGORITHMS", "RS256,ES256")
    )

    REDIS_URL: str = field(default_factory=lambda: os.getenv("REDIS_URL", ""))
    RATE_LIMIT_FAIL_CLOSED: bool = field(
        default_factory=lambda: _bool("RATE_LIMIT_FAIL_CLOSED", True)
    )

    DEEPGRAM_API_KEY: str = field(default_factory=lambda: os.getenv("DEEPGRAM_API_KEY", ""))
    DEEPGRAM_MODEL: str = field(default_factory=lambda: os.getenv("DEEPGRAM_MODEL", "nova-2"))
    DEEPGRAM_LANGUAGE: str = field(default_factory=lambda: os.getenv("DEEPGRAM_LANGUAGE", "en"))
    GROQ_API_KEY: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    GROQ_MODEL: str = field(
        default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    )
    LLM_TIMEOUT_SECONDS: float = field(
        default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))
    )
    TURN_TIMEOUT_SECONDS: float = field(
        default_factory=lambda: float(os.getenv("TURN_TIMEOUT_SECONDS", "120"))
    )
    TTS_VOICE: str = field(default_factory=lambda: os.getenv("TTS_VOICE", "en-US-AriaNeural"))

    AZURE_AUTH_METHOD: str = field(
        default_factory=lambda: os.getenv(
            "AZURE_AUTH_METHOD",
            "default" if os.getenv("ENVIRONMENT") == "production" else "cli",
        )
    )
    AZURE_OPERATION_TIMEOUT_SECONDS: int = field(
        default_factory=lambda: int(os.getenv("AZURE_OPERATION_TIMEOUT_SECONDS", "120"))
    )

    MAX_TEXT_CHARS: int = field(default_factory=lambda: int(os.getenv("MAX_TEXT_CHARS", "8000")))
    MAX_AUDIO_BYTES: int = field(
        default_factory=lambda: int(os.getenv("MAX_AUDIO_BYTES", "960000"))
    )
    MAX_AUDIO_FRAME_BYTES: int = field(
        default_factory=lambda: int(os.getenv("MAX_AUDIO_FRAME_BYTES", "65536"))
    )
    MAX_UPLOAD_BYTES: int = field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    )
    MAX_PDF_PAGES: int = field(default_factory=lambda: int(os.getenv("MAX_PDF_PAGES", "200")))
    MAX_DOCUMENT_CHARS: int = field(
        default_factory=lambda: int(os.getenv("MAX_DOCUMENT_CHARS", "2000000"))
    )
    MAX_KNOWLEDGE_DOCUMENTS: int = field(
        default_factory=lambda: int(os.getenv("MAX_KNOWLEDGE_DOCUMENTS", "100"))
    )
    EMBEDDING_CACHE_DIR: Path = field(
        default_factory=lambda: Path(
            os.getenv("EMBEDDING_CACHE_DIR", str(ROOT_DIR / ".cache" / "fastembed"))
        )
    )
    MAX_HISTORY_MESSAGES: int = field(
        default_factory=lambda: int(os.getenv("MAX_HISTORY_MESSAGES", "100"))
    )
    MAX_HISTORY_CHARS: int = field(
        default_factory=lambda: int(os.getenv("MAX_HISTORY_CHARS", "64000"))
    )
    APPROVAL_TTL_SECONDS: int = field(
        default_factory=lambda: int(os.getenv("APPROVAL_TTL_SECONDS", "120"))
    )

    ROOT_DIR: Path = ROOT_DIR
    STATIC_DIR: Path = ROOT_DIR / "static"
    FRONTEND_DIST_DIR: Path = ROOT_DIR / "frontend" / "dist"

    @property
    def jwks_url(self) -> str:
        return self.OIDC_JWKS_URL or (
            f"{self.SUPABASE_URL}/auth/v1/.well-known/jwks.json" if self.SUPABASE_URL else ""
        )

    @property
    def issuer(self) -> str:
        return self.OIDC_ISSUER or (f"{self.SUPABASE_URL}/auth/v1" if self.SUPABASE_URL else "")

    def validation_errors(self) -> list[str]:
        required = {
            "SUPABASE_URL": self.SUPABASE_URL,
            "SUPABASE_SERVICE_ROLE_KEY": self.SUPABASE_SERVICE_ROLE_KEY,
            "OIDC_ISSUER": self.issuer,
            "OIDC_JWKS_URL": self.jwks_url,
            "DEEPGRAM_API_KEY": self.DEEPGRAM_API_KEY,
            "GROQ_API_KEY": self.GROQ_API_KEY,
        }
        errors = [f"{name} is not set" for name, value in required.items() if not value]
        if self.ENVIRONMENT == "production":
            if not self.REDIS_URL:
                errors.append("REDIS_URL is required in production")
            if not self.ALLOWED_ORIGINS:
                errors.append("ALLOWED_ORIGINS must not be empty")
            if "*" in self.ALLOWED_ORIGINS or "*" in self.ALLOWED_HOSTS:
                errors.append("wildcard origins/hosts are forbidden in production")
            if self.AZURE_AUTH_METHOD == "cli":
                errors.append("AZURE_AUTH_METHOD=cli is forbidden in production")
        if self.AZURE_AUTH_METHOD not in {"cli", "default"}:
            errors.append("AZURE_AUTH_METHOD must be 'cli' or 'default'")
        return errors

    def get_azure_credential(self):
        if self.AZURE_AUTH_METHOD == "cli":
            from azure.identity import AzureCliCredential

            return AzureCliCredential()
        from azure.identity import DefaultAzureCredential

        return DefaultAzureCredential()


settings = Settings()
