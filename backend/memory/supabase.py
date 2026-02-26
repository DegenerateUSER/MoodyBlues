"""
MoodyBlues — Persistent memory backed by Supabase.

Stores conversation history and user preferences across sessions.
Each browser session gets a unique session_id, which maps to a user row.
"""

import logging
from datetime import datetime, timezone

from supabase import create_client, Client
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage

from backend.config import settings

logger = logging.getLogger(__name__)


class SupabaseMemory:
    """Persistent memory store for a single user session.

    Usage:
        memory = SupabaseMemory("session-abc-123")
        await memory.initialize()            # get/create user row
        await memory.add_message("user", "List my VMs")
        msgs = await memory.get_recent_conversations(limit=10)
        await memory.set_preference("preferred_region", "eastus")
        region = await memory.get_preference("preferred_region")
    """

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.user_id: str | None = None
        self._client: Client = create_client(
            settings.SUPABASE_URL, settings.SUPABASE_KEY
        )

    # ──────────────────── Lifecycle ────────────────────

    async def initialize(self) -> str:
        """Get or create a user for this session. Returns user_id."""
        try:
            # Look up existing user
            result = (
                self._client.table("users")
                .select("id")
                .eq("session_id", self.session_id)
                .limit(1)
                .execute()
            )

            if result.data:
                self.user_id = result.data[0]["id"]
                logger.info(f"Loaded existing user {self.user_id} for session {self.session_id}")
            else:
                # Create new user
                result = (
                    self._client.table("users")
                    .insert({"session_id": self.session_id})
                    .execute()
                )
                self.user_id = result.data[0]["id"]
                logger.info(f"Created new user {self.user_id} for session {self.session_id}")

            return self.user_id

        except Exception as e:
            logger.error(f"Failed to initialize memory: {e}")
            raise

    # ──────────────────── Conversations ────────────────────

    async def add_message(
        self, role: str, content: str, tool_name: str | None = None
    ) -> None:
        """Store a conversation message.

        Args:
            role: "user", "assistant", or "tool"
            content: Message text content.
            tool_name: Tool name if role is "tool".
        """
        if not self.user_id:
            logger.warning("Memory not initialized, skipping add_message")
            return

        try:
            self._client.table("conversations").insert({
                "user_id": self.user_id,
                "role": role,
                "content": content,
                "tool_name": tool_name,
            }).execute()
        except Exception as e:
            logger.error(f"Failed to store message: {e}")

    async def get_recent_conversations(self, limit: int = 20) -> list:
        """Retrieve recent conversation messages as LangChain message objects.

        Returns a list of HumanMessage / AIMessage suitable for injecting
        into the agent's message history.
        """
        if not self.user_id:
            return []

        try:
            result = (
                self._client.table("conversations")
                .select("role, content, tool_name, created_at")
                .eq("user_id", self.user_id)
                .order("created_at", desc=False)
                .limit(limit)
                .execute()
            )

            messages = []
            for row in result.data:
                if row["role"] == "user":
                    messages.append(HumanMessage(content=row["content"]))
                elif row["role"] == "assistant":
                    messages.append(AIMessage(content=row["content"]))
                # Skip tool messages for history replay (they need tool_call_id context)

            return messages

        except Exception as e:
            logger.error(f"Failed to load conversations: {e}")
            return []

    async def get_conversation_count(self) -> int:
        """Get total number of stored conversations for this user."""
        if not self.user_id:
            return 0

        try:
            result = (
                self._client.table("conversations")
                .select("id", count="exact")
                .eq("user_id", self.user_id)
                .execute()
            )
            return result.count or 0
        except Exception as e:
            logger.error(f"Failed to count conversations: {e}")
            return 0

    # ──────────────────── Preferences ────────────────────

    async def set_preference(self, key: str, value: str) -> None:
        """Store or update a user preference."""
        if not self.user_id:
            logger.warning("Memory not initialized, skipping set_preference")
            return

        try:
            # Upsert: insert or update on conflict (user_id, key)
            self._client.table("user_preferences").upsert(
                {
                    "user_id": self.user_id,
                    "key": key,
                    "value": value,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                on_conflict="user_id,key",
            ).execute()
            logger.info(f"Preference set: {key}={value}")
        except Exception as e:
            logger.error(f"Failed to set preference: {e}")

    async def get_preference(self, key: str, default: str | None = None) -> str | None:
        """Retrieve a single user preference."""
        if not self.user_id:
            return default

        try:
            result = (
                self._client.table("user_preferences")
                .select("value")
                .eq("user_id", self.user_id)
                .eq("key", key)
                .limit(1)
                .execute()
            )

            if result.data:
                return result.data[0]["value"]
            return default

        except Exception as e:
            logger.error(f"Failed to get preference: {e}")
            return default

    async def get_all_preferences(self) -> dict[str, str]:
        """Retrieve all user preferences as a dict."""
        if not self.user_id:
            return {}

        try:
            result = (
                self._client.table("user_preferences")
                .select("key, value")
                .eq("user_id", self.user_id)
                .execute()
            )

            return {row["key"]: row["value"] for row in result.data}

        except Exception as e:
            logger.error(f"Failed to get preferences: {e}")
            return {}

    async def delete_preference(self, key: str) -> None:
        """Remove a single preference."""
        if not self.user_id:
            return

        try:
            self._client.table("user_preferences").delete().eq(
                "user_id", self.user_id
            ).eq("key", key).execute()
        except Exception as e:
            logger.error(f"Failed to delete preference: {e}")

    # ──────────────────── Helpers ────────────────────

    def format_preferences_for_prompt(self, prefs: dict[str, str]) -> str:
        """Format preferences as a string suitable for injection into the system prompt."""
        if not prefs:
            return ""

        lines = ["The user has the following saved preferences:"]
        for key, value in prefs.items():
            lines.append(f"  - {key}: {value}")
        lines.append("Use these preferences when relevant (e.g., default region, resource group).")
        return "\n".join(lines)
