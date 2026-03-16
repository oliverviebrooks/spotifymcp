"""
Spotify Agent — drives an ollama model with MCP tools via the OpenAI-compatible API.

Usage:
    python agent.py
    python agent.py --model qwen2.5:14b
    python agent.py --model llama3.1:8b
"""

import argparse
import json
import subprocess
import sys
import threading
from pathlib import Path
from openai import OpenAI

# --- MCP subprocess management ---

class MCPClient:
    """Spawns the MCP server as a subprocess and communicates via JSON-RPC over stdio."""

    def __init__(self, server_script: str = "server.py"):
        self.proc = subprocess.Popen(
            [sys.executable, server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._id = 0
        self._lock = threading.Lock()
        self._initialize()

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _send(self, method: str, params: dict = None) -> dict:
        msg = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            msg["params"] = params

        with self._lock:
            line = json.dumps(msg) + "\n"
            self.proc.stdin.write(line)
            self.proc.stdin.flush()
            while True:
                response_line = self.proc.stdout.readline()
                if response_line.strip():
                    return json.loads(response_line)

    def _initialize(self):
        self._send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "spotify-agent", "version": "0.1"},
        })
        self._send("notifications/initialized")

    def list_tools(self) -> list[dict]:
        result = self._send("tools/list")
        return result.get("result", {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict) -> str:
        result = self._send("tools/call", {"name": name, "arguments": arguments})
        content = result.get("result", {}).get("content", [])
        return "\n".join(c.get("text", "") for c in content)

    def close(self):
        self.proc.terminate()


def mcp_tools_to_openai(tools: list[dict]) -> list[dict]:
    """Convert MCP tool definitions to OpenAI function-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("inputSchema", {}),
            },
        }
        for t in tools
    ]


def run_agent(model: str, ollama_url: str = "http://localhost:11434/v1"):
    mcp = MCPClient()
    mcp_tools = mcp.list_tools()
    openai_tools = mcp_tools_to_openai(mcp_tools)

    client = OpenAI(base_url=ollama_url, api_key="ollama")

    print(f"Spotify Agent ready (model: {model}). Type 'quit' to exit.\n")
    print(f"Available tools: {[t['name'] for t in mcp_tools]}\n")

    messages = [
        {
            "role": "system",
            "content": (
                "You are a helpful Spotify assistant. You have access to tools that "
                "control Spotify playback, search the catalog, manage playlists, and "
                "browse the user's library. Use the tools to take actions and look up "
                "accurate information rather than guessing. When the user asks you to "
                "play something, search for it first to get the correct URI, then play it."
            ),
        }
    ]

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye.")
            break
        if not user_input:
            continue

        messages.append({"role": "user", "content": user_input})

        # Agentic loop — keep going until no more tool calls
        while True:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=openai_tools,
                tool_choice="auto",
            )

            msg = response.choices[0].message
            messages.append(msg)

            if not msg.tool_calls:
                print(f"\nAssistant: {msg.content}\n")
                break

            # Execute each tool call
            for tc in msg.tool_calls:
                fn = tc.function
                print(f"  [tool] {fn.name}({fn.arguments})")
                try:
                    args = json.loads(fn.arguments)
                except json.JSONDecodeError:
                    args = {}
                tool_result = mcp.call_tool(fn.name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_result,
                })

    mcp.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spotify agent powered by ollama")
    parser.add_argument("--model", default="qwen3.5:latest", help="Ollama model name")
    parser.add_argument("--url", default="http://localhost:11434/v1", help="Ollama API URL")
    args = parser.parse_args()
    run_agent(model=args.model, ollama_url=args.url)
