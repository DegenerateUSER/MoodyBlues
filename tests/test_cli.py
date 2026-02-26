#!/usr/bin/env python3
"""
MoodyBlues — Interactive CLI for testing the agent (Phase 1).

Usage:
    python tests/test_cli.py

Type natural language commands to interact with the agent.
Type 'quit' or 'exit' to stop. Type 'clear' to reset conversation.
"""

import sys
import os

# Add project root to path so imports work
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_core.messages import HumanMessage
from backend.agent.graph import agent


def main():
    print("=" * 60)
    print("  MoodyBlues — Voice-Controlled Azure Infrastructure Agent")
    print("  Phase 1: Text-Only CLI Mode")
    print("=" * 60)
    print()
    print("Commands: 'quit' to exit, 'clear' to reset conversation")
    print("Try: 'list my Azure VMs' or 'what storage accounts do I have?'")
    print()

    # Conversation state persists across turns
    messages = []

    while True:
        try:
            user_input = input("\033[36mYou > \033[0m").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        if user_input.lower() == "clear":
            messages = []
            print("[Conversation cleared]\n")
            continue

        # Add user message to history
        messages.append(HumanMessage(content=user_input))

        print("\033[33m⏳ Thinking...\033[0m")

        try:
            # Invoke the agent graph
            result = agent.invoke({"messages": messages})

            # Get the last AI message (the final response)
            ai_messages = [
                m for m in result["messages"]
                if hasattr(m, "content") and m.type == "ai" and m.content and not getattr(m, "tool_calls", None)
            ]

            if ai_messages:
                response = ai_messages[-1].content
                print(f"\n\033[32mMoodyBlues > \033[0m{response}\n")
            else:
                print("\n\033[31m[No response from agent]\033[0m\n")

            # Update conversation history with full result
            messages = result["messages"]

        except Exception as e:
            print(f"\n\033[31mError: {e}\033[0m\n")
            # Remove the failed user message so conversation can continue
            messages.pop()


if __name__ == "__main__":
    main()
