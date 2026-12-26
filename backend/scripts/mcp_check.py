"""Check a running Twiggy MCP server the way an external client would.

Run from backend/:  python -m scripts.mcp_check https://YOUR_PUBLIC_HOST
It creates a throwaway evaluation user and places one demo order for that user.
"""

import asyncio
import sys

import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Pune", "budget": 500}


async def check(base: str) -> None:
    response = httpx.post(f"{base}/api/eval/token", json=PROFILE, timeout=120)
    response.raise_for_status()
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    print("1. evaluation token received (not printed)")

    async with httpx2.AsyncClient(headers=headers, timeout=120) as http:
        async with Client(streamable_http_client(f"{base}/mcp", http_client=http)) as client:

            async def call(name: str, args: dict) -> dict:
                result = await client.call_tool(name, args)
                if result.is_error:
                    raise SystemExit(f"{name} failed: {result.content[0].text}")
                return result.structured_content

            tools = [t.name for t in (await client.list_tools()).tools]
            print(f"2. tools/list: {len(tools)} tools: {', '.join(tools)}")
            found = await call("search_restaurants", {"dish_query": "dosa", "max_price": 300})
            dish = found["results"][0]["matching_dishes"][0]
            print(f"3. search_restaurants: {dish['name']} at {found['results'][0]['name']}")
            await call("add_to_cart", {"dish_id": dish["id"]})
            preview = await call("preview_order", {})
            print(f"4. preview_order: total Rs {preview['total']}")
            placed = await call("place_order",
                                {"confirmation_id": preview["confirmation_id"]})
            order_id = placed["order"]["order_id"]
            print(f"5. place_order: {placed['result']} {order_id}")
            tracked = await call("track_order", {"order_id": order_id})
            print(f"6. track_order: {tracked['status']}")
    print("All MCP checks passed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    asyncio.run(check(sys.argv[1].rstrip("/")))
