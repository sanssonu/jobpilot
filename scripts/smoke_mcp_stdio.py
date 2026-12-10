"""M1 acceptance: launch the server over stdio, list tools and call health, like Claude Desktop."""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=["-m", "jobpilot.main"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        print("tools:", [t.name for t in tools.tools])
        result = await session.call_tool("health", {})
        print("health:", json.dumps(result.structured_content or result.content[0].text))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
