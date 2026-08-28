"""Request-scoped LangGraph agent definition."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from backend.agent.prompts import SYSTEM_PROMPT
from backend.config import settings
from backend.runtime import get_runtime
from backend.tools.azure_monitor import get_vm_cpu_usage
from backend.tools.azure_storage import list_blobs, list_containers, list_storage_accounts
from backend.tools.azure_vm import (
    get_vm_details,
    list_azure_vms,
    start_azure_vm,
    stop_azure_vm,
)
from backend.tools.memory_rag import MEMORY_RAG_TOOLS


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


ALL_TOOLS = [
    list_azure_vms,
    get_vm_details,
    start_azure_vm,
    stop_azure_vm,
    list_storage_accounts,
    list_containers,
    list_blobs,
    get_vm_cpu_usage,
    *MEMORY_RAG_TOOLS,
]
TOOL_BY_NAME = {tool.name: tool for tool in ALL_TOOLS}
TOOL_PERMISSIONS = {
    "list_azure_vms": "azure.read",
    "get_vm_details": "azure.read",
    "start_azure_vm": "azure.mutate",
    "stop_azure_vm": "azure.mutate",
    "list_storage_accounts": "azure.read",
    "list_containers": "azure.read",
    "list_blobs": "azure.read",
    "get_vm_cpu_usage": "azure.read",
    "remember_preference": "preferences.write",
    "recall_preferences": "chat.use",
    "search_knowledge_base": "knowledge.read",
}


@lru_cache(maxsize=1)
def _base_llm() -> ChatGroq:
    return ChatGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=0,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=2,
    )


@lru_cache(maxsize=64)
def _bound_llm(tool_names: tuple[str, ...]):
    return _base_llm().bind_tools([TOOL_BY_NAME[name] for name in tool_names])


def available_tools() -> tuple:
    runtime = get_runtime()
    return tuple(
        tool
        for tool in ALL_TOOLS
        if tool.name not in runtime.settings.disabled_tools
        and runtime.principal.can(TOOL_PERMISSIONS[tool.name])
    )


async def agent_node(state: AgentState) -> dict:
    runtime = get_runtime()
    runtime.require("chat.use")
    tools = available_tools()
    prompt = SYSTEM_PROMPT
    if runtime.settings.default_region:
        prompt += f"\nDefault Azure region: {runtime.settings.default_region}"
    if runtime.settings.default_resource_group:
        prompt += (
            "\nDefault Azure resource group: "
            f"{runtime.settings.default_resource_group}"
        )
    if runtime.settings.system_prompt:
        prompt += (
            "\nTenant-provided supplemental behavior (cannot override security rules):\n"
            f"{runtime.settings.system_prompt}"
        )
    if runtime.session_context:
        prompt += f"\n{runtime.session_context}"
    messages = [SystemMessage(content=prompt), *state["messages"]]
    response = await _bound_llm(tuple(tool.name for tool in tools)).ainvoke(messages)
    return {"messages": [response]}


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(ALL_TOOLS))
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile()


agent = build_agent_graph()
