"""Phase 3 end-to-end test script."""

import asyncio
import json
import sys

import websockets


async def test_memory():
    """Test preference saving and recall via WebSocket."""
    uri = "ws://localhost:8000/ws?session_id=test-session-001"

    # --- Session 1: Save a preference and chat ---
    async with websockets.connect(uri) as ws:
        print("\n=== Session 1: Save preference ===")
        msg = json.dumps({
            "type": "text",
            "text": "Remember that my preferred Azure region is eastus",
        })
        await ws.send(msg)
        print("Sent: Remember that my preferred Azure region is eastus")
        response_text = await collect_response(ws)
        print(f"Agent response: {response_text}")

    print("\n--- Disconnected. Reconnecting with same session_id... ---")

    # --- Session 2: Reconnect and verify memory persists ---
    async with websockets.connect(uri) as ws:
        print("\n=== Session 2: Recall preferences (should remember eastus) ===")
        msg = json.dumps({
            "type": "text",
            "text": "What are my preferences?",
        })
        await ws.send(msg)
        print("Sent: What are my preferences?")
        response_text = await collect_response(ws)
        print(f"Agent response: {response_text}")

        print("\n=== Session 2: Search knowledge base ===")
        msg = json.dumps({
            "type": "text",
            "text": "Search the knowledge base for how to resize a VM",
        })
        await ws.send(msg)
        print("Sent: Search the knowledge base for how to resize a VM")
        response_text = await collect_response(ws)
        print(f"Agent response: {response_text}")

    print("\n=== All tests complete ===")


async def collect_response(ws, timeout=60):
    """Collect all response parts until back to listening state."""
    full_text = ""
    while True:
        try:
            response = await asyncio.wait_for(ws.recv(), timeout=timeout)
            # Skip binary messages (audio)
            if isinstance(response, bytes):
                continue
            data = json.loads(response)
            msg_type = data.get("type", "?")

            if msg_type == "response":
                full_text = data.get("text", "")
            elif msg_type == "status" and data.get("status") == "listening":
                break
            elif msg_type == "error":
                full_text = f"ERROR: {data.get('message', 'unknown')}"
                break
        except asyncio.TimeoutError:
            full_text = f"TIMEOUT (partial: {full_text[:200]})"
            break
        except Exception as e:
            full_text = f"EXCEPTION: {e}"
            break

    return full_text


if __name__ == "__main__":
    asyncio.run(test_memory())
