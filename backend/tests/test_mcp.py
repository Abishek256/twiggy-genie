"""A real MCP client talking Streamable HTTP to a real server."""

import asyncio
import json
import socket
import threading
import time

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from app.main import app
from app.models import Dish, Restaurant

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
         "place_order", "track_order", "cancel_order"}


@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


def token_for(base_url, diet="nonveg", allergens=(), city="Bengaluru"):
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    return httpx.post(f"{base_url}/api/eval/token", json=body).json()["token"]


def mcp_session(base_url, token, work):
    async def run():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
            async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http)) as c:
                return await work(c)
    return asyncio.run(run())


async def ok(client, name, **args):
    result = await client.call_tool(name, args)
    assert not result.is_error, result.content[0].text
    return result.structured_content


async def fail(client, name, **args):
    result = await client.call_tool(name, args)
    assert result.is_error
    return result.content[0].text


def test_initialize_and_discover_exactly_eight_tools(base_url):
    async def work(c):
        return c.server_info.name, (await c.list_tools()).tools

    name, tools = mcp_session(base_url, token_for(base_url), work)
    assert name == "twiggy-genie" and {t.name for t in tools} == TOOLS
    by_name = {t.name: t for t in tools}
    for tool in tools:
        assert tool.description and tool.output_schema
        assert tool.input_schema["additionalProperties"] is False
        assert "ctx" not in tool.input_schema.get("properties", {})
    assert by_name["place_order"].input_schema["required"] == ["confirmation_id"]
    assert by_name["add_to_cart"].input_schema["required"] == ["dish_id"]
    assert not by_name["search_restaurants"].input_schema.get("required")


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"},
                                     {"Authorization": "Basic abc"}])
def test_unauthenticated_requests_get_401(base_url, headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    response = httpx.post(f"{base_url}/mcp", json=body, headers={
        "Accept": "application/json, text/event-stream", **headers})
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")


def test_all_eight_tools_in_one_order(base_url, db):
    async def work(c):
        search = await ok(c, "search_restaurants", max_price=300)
        restaurant = search["results"][0]
        dish = restaurant["matching_dishes"][0]
        menu = await ok(c, "get_menu", restaurant_id=restaurant["id"])
        assert dish["id"] in {d["id"] for d in menu["dishes"]}
        await ok(c, "add_to_cart", dish_id=dish["id"], quantity=2)
        cart = await ok(c, "view_cart")
        assert cart["items"][0]["quantity"] == 2
        preview = await ok(c, "preview_order")
        assert preview["total"] == cart["total"]
        placed = await ok(c, "place_order", confirmation_id=preview["confirmation_id"])
        order_id = placed["order"]["order_id"]
        assert "CONFIRMATION_USED" in await fail(
            c, "place_order", confirmation_id=preview["confirmation_id"])
        assert (await ok(c, "track_order", order_id=order_id))["status"] == "PLACED"
        assert (await ok(c, "cancel_order", order_id=order_id))["status"] == "CANCELLED"

    mcp_session(base_url, token_for(base_url), work)


def test_argument_validation(base_url):
    async def work(c):
        assert "exclude_allergen" in await fail(c, "search_restaurants",
                                                exclude_allergen=["peanut"])
        assert "Unsupported allergen" in await fail(c, "search_restaurants",
                                                    exclude_allergens=["sesame"])
        assert "min_rating" in await fail(c, "search_restaurants", min_rating=9)
        assert "confirmation_id" in await fail(c, "place_order")
        assert "quantity" in await fail(c, "add_to_cart", dish_id="D0001", quantity="many")
        assert "INVALID_CONFIRMATION" in await fail(c, "place_order", confirmation_id="CONF_x")
        assert "Unknown" in await fail(c, "delete_everything")

    mcp_session(base_url, token_for(base_url), work)


def test_profile_restrictions_hold_over_mcp(base_url, db):
    meat = db.scalars(select(Dish).join(Restaurant).where(
        Restaurant.city == "Bengaluru", Restaurant.is_open, Dish.veg_type == "nonveg")).first()

    async def work(c):
        error = json.loads((await fail(c, "add_to_cart", dish_id=meat.id)).split(": ", 1)[1])
        assert error["error"] == "DIET_VIOLATION"
        found = await ok(c, "search_restaurants", diet="nonveg", limit=20)
        assert all(d["veg_type"] == "veg" for r in found["results"] for d in r["matching_dishes"])

    mcp_session(base_url, token_for(base_url, diet="veg"), work)


def test_users_are_isolated_over_mcp(base_url):
    first, second = token_for(base_url), token_for(base_url)

    async def place(c):
        await ok(c, "add_to_cart", dish_id="D0001")
        confirmation = (await ok(c, "preview_order"))["confirmation_id"]
        order_id = (await ok(c, "place_order", confirmation_id=confirmation))["order"]["order_id"]
        await ok(c, "add_to_cart", dish_id="D0001")
        return order_id, (await ok(c, "preview_order"))["confirmation_id"]

    order_id, pending = mcp_session(base_url, first, place)

    async def intrude(c):
        assert (await ok(c, "view_cart"))["items"] == []
        assert "ORDER_NOT_FOUND" in await fail(c, "track_order", order_id=order_id)
        assert "ORDER_NOT_FOUND" in await fail(c, "cancel_order", order_id=order_id)
        assert "INVALID_CONFIRMATION" in await fail(c, "place_order", confirmation_id=pending)

    mcp_session(base_url, second, intrude)


def test_concurrent_clients_keep_their_own_identity(base_url):
    tokens = [token_for(base_url, city=city) for city in ("Bengaluru", "Mumbai", "Delhi", "Pune")]

    async def one(token):
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
            async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http)) as c:
                return (await ok(c, "search_restaurants"))["city"]

    async def many():
        return await asyncio.gather(*(one(t) for t in tokens * 3))

    assert asyncio.run(many()) == ["Bengaluru", "Mumbai", "Delhi", "Pune"] * 3
