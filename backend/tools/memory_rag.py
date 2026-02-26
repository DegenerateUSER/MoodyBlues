"""
MoodyBlues — Memory and RAG tools for the agent.

Tools:
  - remember_preference: Store a user preference for future sessions.
  - recall_preferences:  Retrieve all stored user preferences.
  - search_knowledge_base: Search uploaded documents for relevant info.
"""

import asyncio
import logging
from typing import Optional

from langchain_core.tools import tool

from backend.rag.knowledge import get_knowledge_base

logger = logging.getLogger(__name__)

# The active SupabaseMemory instance is set by the WebSocket handler
# so the tools can access the per-session memory.
_active_memory = None


def set_active_memory(memory):
    """Set the active SupabaseMemory instance for the current session.

    Called by the WebSocket handler before invoking the agent.
    """
    global _active_memory
    _active_memory = memory


def get_active_memory():
    """Get the current active memory instance."""
    return _active_memory


@tool
def remember_preference(key: str, value: str) -> str:
    """Remember a user preference for future conversations.

    Store a key-value preference that persists across sessions.
    Use this when the user says things like:
      - "Remember my preferred region is eastus"
      - "My default resource group is production"
      - "I always want to use Standard_B2s VMs"

    Args:
        key: A short descriptive key like 'preferred_region', 'default_resource_group',
             'default_vm_size', 'notification_email', etc.
        value: The value to remember.
    """
    memory = get_active_memory()
    if not memory:
        return "Memory is not available in this session."

    try:
        # Run the async method synchronously (we're called from a sync tool)
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(memory.set_preference(key, value))
        finally:
            loop.close()
        return f"Got it! I'll remember that {key} = {value}."
    except Exception as e:
        logger.error(f"Failed to save preference: {e}")
        return f"Sorry, I couldn't save that preference: {e}"


@tool
def recall_preferences() -> str:
    """Retrieve all stored user preferences.

    Use this when you need to check what the user has previously asked you to remember,
    or when the user asks "what do you remember about me?" or "what are my preferences?"
    """
    memory = get_active_memory()
    if not memory:
        return "Memory is not available in this session."

    try:
        loop = asyncio.new_event_loop()
        try:
            prefs = loop.run_until_complete(memory.get_all_preferences())
        finally:
            loop.close()

        if not prefs:
            return "I don't have any saved preferences for you yet."

        lines = ["Here are your saved preferences:"]
        for k, v in prefs.items():
            lines.append(f"  • {k}: {v}")
        return "\n".join(lines)

    except Exception as e:
        logger.error(f"Failed to recall preferences: {e}")
        return f"Sorry, I couldn't retrieve your preferences: {e}"


@tool
def search_knowledge_base(query: str) -> str:
    """Search the knowledge base for information relevant to the user's question.

    Use this when the user asks about documentation, guides, how-to questions,
    best practices, or anything that might be covered in uploaded documents.
    Examples:
      - "How do I resize a VM?"
      - "What's the process for setting up a VPN?"
      - "Tell me about our backup policy"

    Args:
        query: The search query — use the user's question or a rephrased version.
    """
    try:
        kb = get_knowledge_base()
        results = kb.search(query, k=3)

        if not results:
            return (
                "No relevant documents found in the knowledge base. "
                "The knowledge base may be empty — documents can be uploaded "
                "via the /api/knowledge/upload endpoint."
            )

        # Format results for the agent
        parts = [f"Found {len(results)} relevant document chunks:\n"]
        for i, r in enumerate(results, 1):
            score_pct = r['score'] * 100
            parts.append(
                f"--- Result {i} (from '{r['filename']}', "
                f"relevance: {score_pct:.0f}%) ---\n"
                f"{r['text']}\n"
            )

        return "\n".join(parts)

    except Exception as e:
        logger.error(f"Knowledge base search failed: {e}")
        return f"Knowledge base search failed: {e}"


# Expose tools as a list for easy import
MEMORY_RAG_TOOLS = [remember_preference, recall_preferences, search_knowledge_base]
