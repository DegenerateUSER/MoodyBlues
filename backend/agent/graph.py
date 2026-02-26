"""
MoodyBlues — LangGraph agent definition.

Builds a StateGraph that:
  1. Takes user messages
  2. Sends them to Groq LLM (with tool bindings)
  3. If the LLM wants to call a tool → executes it → loops back
  4. If the LLM gives a final answer → returns it
"""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from backend.config import settings
from backend.agent.prompts import SYSTEM_PROMPT

# --- Import all tools ---
from backend.tools.azure_vm import (
    list_azure_vms,
    get_vm_details,
    start_azure_vm,
    stop_azure_vm,
)
from backend.tools.azure_storage import (
    list_storage_accounts,
    list_containers,
    list_blobs,
)
from backend.tools.azure_monitor import get_vm_cpu_usage
from backend.tools.memory_rag import MEMORY_RAG_TOOLS


# ----- Agent State -----

class AgentState(TypedDict):
    """State that flows through the LangGraph agent.

    `messages` is the conversation history. The `add_messages` annotation
    tells LangGraph to *append* new messages rather than overwrite.
    """
    messages: Annotated[list[AnyMessage], add_messages]


# ----- Tool Registry -----

ALL_TOOLS = [
    # VM tools
    list_azure_vms,
    get_vm_details,
    start_azure_vm,
    stop_azure_vm,
    # Storage tools
    list_storage_accounts,
    list_containers,
    list_blobs,
    # Monitor tools
    get_vm_cpu_usage,
    # Memory & RAG tools (Phase 3)
    *MEMORY_RAG_TOOLS,
]


# ----- LLM Setup -----

def _create_llm():
    """Create the Groq LLM with tools bound."""
    llm = ChatGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=0,  # deterministic for tool calling
    )
    # Bind tools so the LLM knows what it can call
    return llm.bind_tools(ALL_TOOLS)


# ----- Session Context -----

# Per-session context injected into the system prompt (preferences, history notes).
# Set by the WebSocket handler before invoking the agent.
_session_context: str = ""


def set_session_context(context: str):
    """Set additional context to append to the system prompt."""
    global _session_context
    _session_context = context


# ----- Graph Nodes -----

def agent_node(state: AgentState) -> dict:
    """The 'thinking' node — calls the LLM to decide what to do next.

    Prepends the system prompt (with session context), then sends
    the full conversation to the LLM.
    The LLM either:
      - Returns a text response (final answer) → goes to END
      - Returns tool_calls → goes to ToolNode
    """
    llm = _create_llm()
    full_prompt = SYSTEM_PROMPT
    if _session_context:
        full_prompt += "\n" + _session_context
    messages = [SystemMessage(content=full_prompt)] + state["messages"]
    response = llm.invoke(messages)
    return {"messages": [response]}


# ----- Build the Graph -----

def build_agent_graph() -> StateGraph:
    """Construct and compile the LangGraph agent.

    Graph structure:
        START → agent → (tools_condition) → tools → agent → ... → END

    Returns:
        A compiled LangGraph that can be invoked with messages.
    """
    graph = StateGraph(AgentState)

    # Add nodes
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(ALL_TOOLS))

    # Set entry point
    graph.set_entry_point("agent")

    # Conditional edge: if LLM returned tool_calls → go to "tools", else → END
    graph.add_conditional_edges("agent", tools_condition)

    # After tools execute, loop back to agent so it can process results
    graph.add_edge("tools", "agent")

    return graph.compile()


# ----- Compiled Graph (singleton) -----

agent = build_agent_graph()
