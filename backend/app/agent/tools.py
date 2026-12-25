"""The agent's only route to commerce operations: the same MCP server external clients use."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from ..config import settings
from ..mcp_server import endpoint

# Never offered to the model. Only the approval gate in core.py may call it.
RESERVED = {"place_order"}


@asynccontextmanager
async def connect(token: str) -> AsyncIterator[Client]:
    """An authenticated MCP client. In-process unless MCP_URL points elsewhere."""
    transport = None if settings.mcp_url else httpx2.ASGITransport(app=endpoint)
    url = settings.mcp_url or "http://twiggy.internal/mcp"
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                  transport=transport, timeout=30) as http:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            yield client


async def declarations(client: Client) -> list[dict]:
    """MCP tool schemas as Gemini function declarations."""
    tools = (await client.list_tools()).tools
    return [{"name": t.name, "description": t.description, "parametersJsonSchema": t.input_schema}
            for t in tools if t.name not in RESERVED]
