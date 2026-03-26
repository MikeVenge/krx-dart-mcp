"""
Test MCP Client
===============
Connects to the running DART Korean Stock Data MCP server
and fetches 10 years of Samsung Electronics historical prices.

Usage:
    1. Start the server:  python server.py
    2. Run this test:     python test_mcp.py
"""

import asyncio
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

SERVER_URL = "http://localhost:8000/mcp/"


async def main():
    transport = StreamableHttpTransport(SERVER_URL)
    async with Client(transport) as client:
        # 1. List available tools
        tools = await client.list_tools()
        print("=== Available Tools ===")
        for t in tools:
            print(f"  - {t.name}")
        print()

        # 2. Get 10-year historical price for Samsung Electronics (005930)
        print("=== Samsung Electronics (005930) — 10-Year Price History ===")
        result = await client.call_tool(
            "get_stock_price",
            {"ticker": "005930", "start_date": "20160326", "end_date": "20260326"},
        )
        for item in result.content:
            print(item.text)


if __name__ == "__main__":
    asyncio.run(main())
