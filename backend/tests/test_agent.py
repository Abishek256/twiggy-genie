"""The agent with a scripted model: real MCP server and database, no network."""

import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.agent import constraints as read
from app.agent.llm import GeminiClient, LLMError, get_llm
from app.database import utcnow
from app.main import app
from app.models import Confirmation, Dish, Order, Restaurant


def say(text):
    return {"role": "model", "parts": [{"text": text}]}


def use(name, **args):
    return {"role": "model", "parts": [
        {"functionCall": {"id": f"c_{name}", "name": name, "args": args},
         "thoughtSignature": "sig-abc"}]}


class Script:
    def __init__(self):
        self.steps, self.seen = [], []

    async def generate(self, system, contents, tools):
        self.seen.append((system, json.loads(json.dumps(contents)), tools))
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step, {"model": "script", "input_tokens": 1, "output_tokens": 1}


class Genie:
    def __init__(self, client, diet="nonveg", allergens=(), city="Bengaluru"):
        self.client, self.script, self.cid = client, Script(), None
        body = {"diet": diet, "allergens": list(allergens), "city": city}
        token = client.post("/api/eval/token", json=body).json()["token"]
        self.h = {"Authorization": f"Bearer {token}"}

    def say(self, message, *steps, approve=None):
        app.dependency_overrides[get_llm] = lambda: self.script
        self.script.steps = list(steps)
        response = self.client.post("/api/chat", headers=self.h, json={
            "message": message, "conversation_id": self.cid, "approve_confirmation_id": approve})
        assert response.status_code == 200, response.text
        data = response.json()
        self.cid = data["conversation_id"]
        assert not self.script.steps, "model was not asked as often as expected"
        return data

    def cart(self):
        return self.client.get("/api/cart", headers=self.h).json()["items"]

    def orders(self):
        return self.client.get("/api/orders", headers=self.h).json()

    def ready(self, dish="D0001", quantity=1):
        """Add a dish and show its preview."""
        return self.say(f"order {dish}", use("add_to_cart", dish_id=dish, quantity=quantity),
                        use("preview_order"))


@pytest.fixture
def genie(client):
    yield lambda **kw: Genie(client, **kw)
    app.dependency_overrides.clear()


def results(data, tool):
    return [t for t in data["trace"] if t["tool"] == tool]


def test_model_is_never_offered_place_order(genie):
    g = genie()
    g.say("hi", say("Hello"))
    tools = {t["name"] for t in g.script.seen[0][2]}
    assert len(tools) == 7 and "place_order" not in tools


def test_preview_then_yes_places_the_order(genie):
    g = genie()
    shown = g.ready()
    assert "Total ₹373" in shown["reply"] and shown["pending"] and g.orders() == []
    done = g.say("yes, place it")  # no model call at all
    assert done["order"]["total"] == 373 and len(g.orders()) == 1
    assert [t["tool"] for t in done["trace"]] == ["place_order"]


def test_model_cannot_order_by_itself(genie):
    g = genie()
    g.ready()
    data = g.say("what time is it", use("place_order", confirmation_id="x"), say("I cannot"))
    assert g.orders() == [] and data["order"] is None


@pytest.mark.parametrize("reply", ["ok", "yes but make it two", "sounds good?", "is it spicy",
                                   "I did not say yes", "don't place it yet, show the menu"])
def test_unclear_replies_are_not_approval(genie, reply):
    g = genie()
    g.ready()
    g.say(reply, say("Sure"))
    assert g.orders() == []
    g.say("yes", say("What would you like?"))  # the old approval has lapsed
    assert g.orders() == []


def test_decline_and_stale_button(genie):
    g = genie()
    pending = g.ready()["pending"]
    assert "not placed" in g.say("no")["reply"]
    assert "no longer current" in g.say("Confirm", approve=pending["id"])["reply"]
    assert g.orders() == []


def test_confirm_button(genie):
    g = genie()
    pending = g.ready()["pending"]
    assert g.say("Confirm", approve=pending["id"])["order"]


def test_expired_preview_is_replaced_not_ordered(genie, db):
    g = genie()
    cid = g.ready()["pending"]["id"]
    db.get(Confirmation, cid).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    data = g.say("yes")
    assert "new preview" in data["reply"] and data["pending"]["id"] != cid and g.orders() == []
    assert g.say("yes")["order"]


def test_over_2000_asks_twice(genie, db):
    g = genie()
    before = db.scalar(select(func.count(Order.id)))
    g.ready(quantity=10)
    first = g.say("yes")
    assert "second approval" in first["reply"] and first["order"] is None
    assert db.scalar(select(func.count(Order.id))) == before
    assert g.say("yes")["order"]["total"] == 3460


def test_multi_turn_quantity_and_history(genie):
    g = genie()
    g.say("add D0001", use("add_to_cart", dish_id="D0001"), say("Added"))
    g.say("make it two", use("add_to_cart", dish_id="D0001", quantity=2, mode="set"),
          say("Two now"))
    assert g.cart()[0]["quantity"] == 2
    history = g.script.seen[-1][1]
    assert history[0]["parts"][0]["text"] == "add D0001"
    assert history[1]["parts"][0]["thoughtSignature"] == "sig-abc"  # replayed unchanged
    assert history[2]["parts"][0]["functionResponse"]["id"] == "c_add_to_cart"


def test_stated_budget_is_enforced_even_if_model_ignores_it(genie):
    g = genie()
    data = g.say("something under 300",
                 use("add_to_cart", dish_id="D0001"), say("x"))  # unseen dish: allowed by ID only
    assert data["trace"][0]["error"] == "BLOCKED"
    data = g.say("add D0001", use("add_to_cart", dish_id="D0001"),
                 use("preview_order", max_total=9999), say("Over budget"))
    assert results(data, "preview_order")[0]["args"]["max_total"] == 300
    assert results(data, "preview_order")[0]["error"] == "OVER_REQUEST_BUDGET"
    assert data["pending"] is None


def test_allergy_said_in_chat_is_enforced(genie, db):
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Restaurant.city == "Bengaluru", Restaurant.is_open,
        Dish.allergen_rows.any(allergen="soy"))).first()
    g = genie()
    data = g.say("I am allergic to soy",
                 use("search_restaurants", limit=20),
                 use("get_menu", restaurant_id=dish.restaurant_id),
                 use("add_to_cart", dish_id=dish.id), say("Cannot"))
    assert results(data, "search_restaurants")[0]["args"]["exclude_allergens"] == ["soy"]
    assert results(data, "add_to_cart")[0]["error"] == "BLOCKED" and g.cart() == []


def test_uncheckable_allergy_blocks_ordering(genie):
    g = genie()
    data = g.say("I'm allergic to sesame, add D0001",
                 use("add_to_cart", dish_id="D0001"), say("I cannot verify sesame"))
    assert data["trace"][0]["error"] == "BLOCKED" and g.cart() == []


def test_backend_refusal_reaches_the_model(genie):
    g = genie(diet="jain")
    data = g.say("add D0001", use("add_to_cart", dish_id="D0001"), say("Not Jain"))
    assert data["trace"][0]["error"] == "DIET_VIOLATION"
    response = g.script.seen[-1][1][-1]["parts"][0]["functionResponse"]["response"]
    assert response["error"]["error"] == "DIET_VIOLATION"


def test_cancel_needs_the_users_word(genie):
    g = genie()
    g.ready()
    order_id = g.say("yes")["order"]["order_id"]
    data = g.say("track it", use("cancel_order", order_id=order_id), say("Want to cancel?"))
    assert data["trace"][0]["error"] == "BLOCKED" and g.orders()[0]["status"] == "PLACED"
    g.say("yes", use("cancel_order", order_id=order_id), say("Cancelled"))
    assert g.orders()[0]["status"] == "CANCELLED"


def test_model_failure_is_reported_honestly(genie):
    g = genie()
    data = g.say("add D0001", use("add_to_cart", dish_id="D0001"), LLMError("HTTP 429: quota"))
    assert "unavailable" in data["reply"] and "cart was changed" in data["reply"]
    g.say("hi", say("Hello"))
    assert len(g.script.seen[-1][1]) == 1  # the broken turn was removed from history


def test_runaway_tool_loop_stops(genie):
    g = genie()
    data = g.say("loop", *[use("view_cart")] * 8)
    assert "too many steps" in data["reply"]


def test_conversations_are_private(genie):
    a, b = genie(), genie()
    a.ready()
    b.cid = a.cid  # even with the same conversation id
    b.say("yes", say("Nothing to confirm"))
    assert a.orders() == [] and b.orders() == []
    assert len(b.script.seen[-1][1]) == 1


def test_stream_emits_trace_then_result(genie):
    g = genie()
    app.dependency_overrides[get_llm] = lambda: g.script
    g.script.steps = [use("view_cart"), say("Empty")]
    text = g.client.post("/api/chat/stream", headers=g.h, json={"message": "show cart"}).text
    events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
    assert [e["type"] for e in events] == ["tool_start", "tool_end", "final"]
    assert events[-1]["reply"] == "Empty"


def test_chat_requires_token_and_key(client, genie):
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
    app.dependency_overrides[get_llm] = lambda: None
    assert client.post("/api/chat", headers=genie().h, json={"message": "hi"}).status_code == 503


@pytest.mark.parametrize("text,expected", [
    ("order something spicy under 300 that arrives in 30 minutes", 300),
    ("a dessert under ₹150", 150), ("deliver within 30 minutes", None),
    ("lunch for 2 people, max Rs 1,200", 1200), ("300 se kam mein", 300), ("10 biryanis", None),
])
def test_budget_reading(text, expected):
    assert read.budget(text) == expected


@pytest.mark.parametrize("text,found,unknown", [
    ("no peanuts, I am vegetarian", {"peanut"}, set()),
    ("chinese food, I am allergic to soy", {"soy"}, set()),
    ("a dinner without dairy under 350", {"dairy"}, set()),
    ("jain food, gluten free", {"gluten"}, set()),
    ("allergic to eggs and tree nuts", {"egg", "tree_nut"}, set()),
    ("I have a peanut allergy", {"peanut"}, set()),
    ("I'm allergic to sesame", set(), {"sesame"}), ("no, the other one", set(), set()),
])
def test_allergen_reading(text, found, unknown):
    assert read.allergens(text) == (found, unknown)


@pytest.mark.parametrize("text", ["yes", "Yes please!", "confirm the order", "go ahead",
                                  "haan order kar do", "ok place it"])
def test_clear_approvals(text):
    assert read.is_affirmative(text)


# ---- Gemini client against a fake HTTP server ----

def gemini(handler, **kw):
    return GeminiClient("k", "main", "backup", httpx.MockTransport(handler), delays=(0,), **kw)


USER = [{"role": "user", "parts": [{"text": "hi"}]}]
REPLY = {"candidates": [{"content": {"parts": [{"text": "yo", "thoughtSignature": "s"}]}}],
         "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2,
                           "thoughtsTokenCount": 3}}


def test_gemini_request_and_usage():
    def handler(request):
        assert request.headers["x-goog-api-key"] == "k" and "key=" not in str(request.url)
        assert json.loads(request.content)["tools"][0]["functionDeclarations"] == []
        return httpx.Response(200, json=REPLY)

    content, usage = asyncio.run(gemini(handler).generate("s", USER, []))
    assert content["parts"][0]["thoughtSignature"] == "s"
    assert (usage["input_tokens"], usage["output_tokens"]) == (5, 5)


def test_gemini_retries_then_falls_back():
    calls = []

    def handler(request):
        calls.append(request.url.path.split("/")[-1])
        return httpx.Response(429 if "main" in calls[-1] else 200,
                              json=REPLY if "backup" in calls[-1] else {})

    _, usage = asyncio.run(gemini(handler).generate("s", USER, []))
    assert usage["model"] == "backup" and calls[:2] == ["main:generateContent"] * 2


def test_gemini_bad_key_fails_without_leaking_it():
    def handler(_):
        return httpx.Response(400, json={"error": {"message": "API key not valid"}})

    with pytest.raises(LLMError, match="API key not valid"):
        asyncio.run(gemini(handler).generate("s", USER, []))


def test_cart_filled_outside_chat_is_checked_against_chat_limits(genie, db):
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Restaurant.city == "Bengaluru", Restaurant.is_open,
        Dish.allergen_rows.any(allergen="soy"))).first()
    g = genie()
    g.client.post("/api/cart/items", headers=g.h, json={"dish_id": dish.id})
    data = g.say("I am allergic to soy, order my cart", use("preview_order"), say("It has soy"))
    assert results(data, "preview_order") and data["pending"] is None
    assert g.script.seen[-1][1][-1]["parts"][0]["functionResponse"]["response"]["error"][
        "error"] == "BREAKS_REQUEST"
    g.say("yes", say("Nothing to confirm"))
    assert g.orders() == []


def test_ui_gets_preview_data_and_suggestions(genie):
    g = genie()
    data = g.say("find dosa", use("search_restaurants", dish_query="dosa"), say("Here"))
    assert data["suggestions"] and {"id", "name", "price", "restaurant_name"} <= set(
        data["suggestions"][0])
    shown = g.ready(quantity=10)
    assert shown["pending"]["preview"]["items"][0]["quantity"] == 10
    second = g.say("yes")["pending"]
    assert second["second_approval"] and second["preview"]["total"] == second["total"]


def test_search_cap_leaves_room_for_delivery(client):
    genie = Genie(client)
    data = genie.say("a dish under 150", use("search_restaurants"), say("Here are some."))
    assert data["trace"][0]["args"]["max_price"] == 120


def test_add_another_one_adds_exactly_one(genie):
    g = genie()
    g.ready()
    # The model passes the new total (2) as an amount to add, which would make 3.
    g.say("Add another one.", use("add_to_cart", dish_id="D0001", quantity=2),
          use("preview_order"))
    assert g.cart()[0]["quantity"] == 2
    g.say("add 2 more", use("add_to_cart", dish_id="D0001", quantity=2), use("preview_order"))
    assert g.cart()[0]["quantity"] == 4
