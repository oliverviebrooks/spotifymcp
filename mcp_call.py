"""
Call any MCP tool from the command line.

Usage:
    python3 mcp_call.py <tool_name> [key=value ...]

Examples:
    python3 mcp_call.py resume
    python3 mcp_call.py pause
    python3 mcp_call.py set_volume volume_percent=50
    python3 mcp_call.py search query="Radiohead" limit=5
    python3 mcp_call.py get_currently_playing
"""

import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def parse_args(args: list[str]) -> dict:
    result = {}
    for arg in args:
        if "=" in arg:
            key, val = arg.split("=", 1)
            # Try to coerce types
            try:
                result[key] = json.loads(val)
            except json.JSONDecodeError:
                result[key] = val
    return result


async def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    tool_name = sys.argv[1]
    tool_args = parse_args(sys.argv[2:])

    url = os.environ.get("MCP_URL", "http://127.0.0.1:9000/mcp")
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()

            if tool_name == "list":
                tools = await session.list_tools()
                for t in tools.tools:
                    print(f"  {t.name}: {t.description.splitlines()[0]}")
                return

            result = await session.call_tool(tool_name, tool_args)
            for content in result.content:
                print(content.text)


asyncio.run(main())
