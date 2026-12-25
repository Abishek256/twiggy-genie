import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal, utcnow
from app.errors import DomainError
from app.models import Confirmation, Dish, Order, Restaurant, User
from app.services import delivery, orders
from app.services.delivery import eta_minutes, haversine_km, within_hours
from scripts.import_dataset import DATA_DIR, import_dataset

CITY = "Bengaluru"


class Shopper:
    def __init__(self, client, diet="nonveg", allergens=(), city=CITY, budget=None):
        body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        self.client = client
        token = client.post("/api/eval/token", json=body).json()["token"]
        self.h = {"Authorization": f"Bearer {token}"}

    def get(self, path, **kw):
        return self.client.get(path, headers=self.h, **kw)

    def post(self, path, json=None):
        return self.client.post(path, headers=self.h, json=json)

    def add(self, dish_id, quantity=1, **kw):
        return self.post("/api/cart/items", {"dish_id": dish_id, "quantity": quantity, **kw})

    def preview(self, **body):
        return self.post("/api/orders/preview", body or None)

    def place(self, confirmation_id):
        return self.post("/api/orders", {"confirmation_id": confirmation_id})

    def order(self, dish_id, quantity=1):
        assert self.add(dish_id, quantity).status_code == 200
        return self.place(self.preview().json()["confirmation_id"]).json()


@pytest.fixture
def shopper(client):
    return lambda **kw: Shopper(client, **kw)


def find(db, *where, city=CITY, is_open=True):
    return db.scalars(select(Dish).join(Restaurant).where(
        Restaurant.city == city, Restaurant.is_open == is_open, *where).order_by(Dish.id)).first()


def count_orders(db):
    return db.scalar(select(func.count(Order.id)))


def error(response):
    return response.json()["error"]


# ---- search and menu ----

def test_search_respects_profile_and_filters(shopper, db):
    s = shopper(diet="veg", allergens=["peanut"])
    body = s.get("/api/restaurants", params={"max_price": 300, "min_spice": 3, "min_rating": 4,
                                             "max_delivery_time": 30, "limit": 20}).json()
    assert body["results"]
    for r in body["results"]:
        assert r["is_open"] and r["orderable"] and r["city"] == CITY and r["rating"] >= 4
        assert "description" not in r
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
            assert d["price"] <= 300 and d["spice_level"] >= 3 and d["eta_minutes"] <= 30


def test_request_diet_cannot_loosen_profile(shopper):
    body = shopper(diet="veg").get("/api/restaurants", params={"diet": "nonveg", "limit": 20}).json()
    assert all(d["veg_type"] == "veg" for r in body["results"] for d in r["matching_dishes"])


def test_search_excludes_closed_and_unserved(shopper, db):
    closed = set(db.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(False))))
    for city in ("Bengaluru", "Mumbai", "Delhi"):
        body = shopper(city=city).get("/api/restaurants", params={"limit": 20}).json()
        assert not closed & {r["id"] for r in body["results"]}
    assert "no restaurants" in shopper(city="Salem").get("/api/restaurants").json()["message"]
    other = shopper().get("/api/restaurants", params={"city": "Pune"}).json()
    assert other["results"] == [] and "profile city" in other["message"]


def test_menu_hides_unsafe_dishes(shopper):
    body = shopper(diet="jain", allergens=["gluten"]).get("/api/restaurants/R001/menu").json()
    assert body["dishes"] and body["hidden_by_your_restrictions"] > 0
    assert all(d["jain_friendly"] and "gluten" not in d["allergens"] for d in body["dishes"])
    assert shopper().get("/api/restaurants/R999/menu").status_code == 404


# ---- ETA and hours ----

def test_eta_is_prep_plus_travel(db):
    assert 1140 < haversine_km(12.97, 77.59, 28.61, 77.21) * 0.66 < 1180
    r = db.get(Restaurant, "R001")
    assert eta_minutes((r.lat, r.lng), r, 12) == 12
    km = haversine_km(r.lat + 0.1, r.lng, r.lat, r.lng)
    assert eta_minutes((r.lat + 0.1, r.lng), r, 12) == 12 + -(-km * 60 // 25)
    assert eta_minutes(None, r, 12) is None


@pytest.mark.parametrize("hours,utc_hour,expected", [
    ("10:00-23:00", 6, True), ("10:00-23:00", 20, False),     # 11:30 and 01:30 IST
    ("18:00-02:00", 20, True), ("18:00-02:00", 6, False),
])
def test_opening_hours_in_ist(hours, utc_hour, expected):
    assert within_hours(hours, datetime(2026, 12, 23, utc_hour, tzinfo=timezone.utc)) is expected


# ---- cart ----

def test_cart_add_set_remove_and_pricing(shopper, db):
    s, dish = shopper(), find(db)
    s.add(dish.id)
    cart = s.add(dish.id).json()
    assert cart["items"][0]["quantity"] == 2
    assert cart["total"] == 2 * dish.price + settings.delivery_fee
    assert s.add(dish.id, 5, mode="set").json()["items"][0]["quantity"] == 5
    assert s.add(dish.id, 0, mode="set").json()["items"] == []
    assert error(s.add(dish.id, 0)) == "INVALID_QUANTITY"
    assert error(s.add(dish.id, 51)) == "INVALID_QUANTITY"
    assert error(s.add("D9999")) == "DISH_NOT_FOUND"


@pytest.mark.parametrize("profile,condition,code", [
    ({"diet": "veg"}, Dish.veg_type == "nonveg", "DIET_VIOLATION"),
    ({"diet": "veg"}, Dish.veg_type == "egg", "DIET_VIOLATION"),
    ({"diet": "jain"}, (Dish.veg_type == "veg") & Dish.jain_friendly.is_(False),
     "DIET_VIOLATION"),
    ({"diet": "eggetarian"}, Dish.veg_type == "nonveg", "DIET_VIOLATION"),
    ({"allergens": ["peanuts"]}, Dish.allergen_rows.any(allergen="peanut"),
     "ALLERGEN_VIOLATION"),
])
def test_cart_refuses_unsafe_dishes(shopper, db, profile, condition, code):
    s = shopper(**profile)
    assert error(s.add(find(db, condition).id)) == code
    assert s.get("/api/cart").json()["items"] == []


def test_cart_refuses_closed_restaurant(shopper, db):
    dish = find(db, is_open=False)
    assert error(shopper().add(dish.id)) == "RESTAURANT_CLOSED"


def test_one_restaurant_per_cart(shopper, db):
    s, a = shopper(), find(db)
    b = find(db, Dish.restaurant_id != a.restaurant_id)
    s.add(a.id)
    assert error(s.add(b.id)) == "DIFFERENT_RESTAURANT"
    assert [i["dish_id"] for i in s.get("/api/cart").json()["items"]] == [a.id]
    assert [i["dish_id"] for i in s.add(b.id, replace_cart=True).json()["items"]] == [b.id]


def test_other_city_can_be_carted_but_not_ordered(shopper):
    s = shopper(diet="veg", allergens=["peanuts"], city="Salem", budget=500)
    cart = s.add("D0001")  # the dataset README's example call
    assert cart.status_code == 200
    assert cart.json()["problems"][0]["code"] == "OUT_OF_DELIVERY_AREA"
    assert error(s.preview()) == "OUT_OF_DELIVERY_AREA"


# ---- preview and placement ----

def test_full_order_flow(shopper, db):
    s, dish = shopper(), find(db)
    s.add(dish.id, 2)
    preview = s.preview().json()
    assert preview["confirmation_id"].startswith("CONF_") and preview["status"] == "PENDING"
    placed = s.place(preview["confirmation_id"]).json()
    order = placed["order"]
    assert placed["result"] == "PLACED" and order["status"] == "PLACED"
    assert order["total"] == preview["total"] and order["can_cancel"]
    assert s.get("/api/cart").json()["items"] == []
    assert s.get(f"/api/orders/{order['order_id']}").json()["history"][0]["status"] == "PLACED"
    assert len(s.get("/api/orders").json()) == 1


def test_cannot_place_without_a_real_confirmation(shopper, db):
    s = shopper()
    s.add(find(db).id)
    before = count_orders(db)
    assert error(s.place("CONF_made_up")) == "INVALID_CONFIRMATION"
    assert s.post("/api/orders", {}).status_code == 422
    assert error(shopper().preview()) == "EMPTY_CART"
    assert count_orders(db) == before


def test_confirmation_is_single_use_and_owned(shopper, db):
    a, b, dish = shopper(), shopper(), find(db)
    a.add(dish.id)
    b.add(dish.id)
    cid = a.preview().json()["confirmation_id"]
    assert error(b.place(cid)) == "INVALID_CONFIRMATION"
    assert a.place(cid).json()["result"] == "PLACED"
    a.add(dish.id)  # same cart contents again
    assert error(a.place(cid)) == "CONFIRMATION_USED"


def test_expired_and_superseded_confirmations(shopper, db):
    s = shopper()
    s.add(find(db).id)
    old = s.preview().json()["confirmation_id"]
    new = s.preview().json()["confirmation_id"]
    assert error(s.place(old)) == "CONFIRMATION_SUPERSEDED"
    db.get(Confirmation, new).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert error(s.place(new)) == "CONFIRMATION_EXPIRED"


def test_cart_change_voids_approval_even_if_reverted(shopper, db):
    s, dish = shopper(), find(db)
    s.add(dish.id)
    cid = s.preview().json()["confirmation_id"]
    s.add(dish.id, 2, mode="set")
    s.add(dish.id, 1, mode="set")
    assert error(s.place(cid)) == "ORDER_CHANGED"
    assert error(s.place(cid)) == "CONFIRMATION_SUPERSEDED"


@pytest.mark.parametrize("change,code", [
    ("price", "ORDER_CHANGED"), ("closed", "RESTAURANT_CLOSED"),
    ("unavailable", "DISH_UNAVAILABLE"), ("allergy", "ALLERGEN_VIOLATION"),
    ("address", "ORDER_CHANGED"),
])
def test_conditions_are_rechecked_at_placement(shopper, db, change, code):
    s = shopper()
    dish = find(db, Dish.allergen_rows.any(allergen="dairy"))
    restaurant = dish.restaurant
    original_price = dish.price
    s.add(dish.id)
    cid = s.preview().json()["confirmation_id"]
    before = count_orders(db)
    if change == "price":
        dish.price += 50
    elif change == "closed":
        restaurant.is_open = False
    elif change == "unavailable":
        dish.is_available = False
    if change == "allergy":
        s.client.patch("/api/profile", headers=s.h, json={"allergens": ["milk"]})
    elif change == "address":
        s.client.patch("/api/profile", headers=s.h, json={"address": "221B Baker Street"})
    db.commit()
    try:
        assert error(s.place(cid)) == code
        assert count_orders(db) == before
    finally:
        dish.price, dish.is_available, restaurant.is_open = original_price, True, True
        db.commit()


def test_request_budget_is_hard_and_profile_budget_warns(shopper, db):
    dish = find(db)
    s = shopper(budget=dish.price)  # delivery fee pushes it over
    s.add(dish.id)
    assert error(s.preview(max_total=dish.price)) == "OVER_REQUEST_BUDGET"
    ok = s.preview(max_total=dish.price + settings.delivery_fee).json()
    assert [w["code"] for w in ok["warnings"]] == ["OVER_DEFAULT_BUDGET"]


def test_large_order_needs_two_approvals(shopper, db):
    s, dish = shopper(), find(db, Dish.price >= 250)
    s.add(dish.id, 10)
    preview = s.preview().json()
    assert preview["requires_second_confirmation"] and preview["total"] > 2000
    before = count_orders(db)
    first = s.place(preview["confirmation_id"]).json()
    assert first["result"] == "SECOND_CONFIRMATION_REQUIRED" and first["order"] is None
    assert count_orders(db) == before
    assert error(s.place(preview["confirmation_id"])) == "CONFIRMATION_USED"
    assert s.place(first["confirmation_id"]).json()["result"] == "PLACED"
    assert count_orders(db) == before + 1


def test_concurrent_submissions_create_one_order(shopper, db):
    s = shopper()
    s.add(find(db).id)
    cid = s.preview().json()["confirmation_id"]
    user_id = db.get(Confirmation, cid).user_id
    before = count_orders(db)

    def submit(_):
        with SessionLocal() as session:
            try:
                return orders.place_order(session, session.get(User, user_id), cid)["result"]
            except DomainError as exc:
                return exc.code

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(submit, range(8)))
    db.rollback()
    assert sorted(results) == ["CONFIRMATION_USED"] * 7 + ["PLACED"]
    assert count_orders(db) == before + 1


# ---- tracking and cancellation ----

def test_lifecycle_advances_one_step_at_a_time(shopper, db):
    s = shopper()
    order_id = s.order(find(db).id)["order"]["order_id"]
    order = db.get(Order, order_id)
    step = timedelta(seconds=settings.order_step_seconds)
    seen = []
    for n in range(1, 6):
        orders.advance(db, order, order.created_at + n * step)
        seen.append(order.status)
    assert seen == ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"]
    assert [h.status for h in order.history] == list(orders.FLOW)
    assert error(s.post(f"/api/orders/{order_id}/cancel")) == "CANCEL_NOT_ALLOWED"


def test_late_tick_still_records_every_status(shopper, db):
    order = db.get(Order, shopper().order(find(db).id)["order"]["order_id"])
    orders.advance_all(db, utcnow() + timedelta(hours=1))
    db.refresh(order)
    assert [h.status for h in order.history] == list(orders.FLOW)


@pytest.mark.parametrize("steps,allowed", [(0, True), (1, True), (2, False), (3, False)])
def test_cancellation_policy(shopper, db, steps, allowed):
    s = shopper()
    order = db.get(Order, s.order(find(db).id)["order"]["order_id"])
    orders.advance(db, order, order.created_at
                   + timedelta(seconds=steps * settings.order_step_seconds))
    order.created_at = utcnow() - timedelta(seconds=steps * settings.order_step_seconds)
    db.commit()
    response = s.post(f"/api/orders/{order.id}/cancel")
    if allowed:
        assert response.json()["status"] == "CANCELLED"
        orders.advance_all(db, utcnow() + timedelta(hours=1))
        assert s.get(f"/api/orders/{order.id}").json()["status"] == "CANCELLED"
        assert error(s.post(f"/api/orders/{order.id}/cancel")) == "ALREADY_CANCELLED"
    else:
        assert error(response) == "CANCEL_NOT_ALLOWED"


def test_users_cannot_see_each_others_carts_or_orders(shopper, db):
    a, b = shopper(), shopper()
    order_id = a.order(find(db).id)["order"]["order_id"]
    a.add(find(db).id)
    assert b.get("/api/cart").json()["items"] == []
    assert b.get("/api/orders").json() == []
    assert b.get(f"/api/orders/{order_id}").status_code == 404
    assert b.post(f"/api/orders/{order_id}/cancel").status_code == 404


def test_commerce_routes_require_a_token(client):
    for method, path in [("get", "/api/restaurants"), ("get", "/api/restaurants/R001/menu"),
                         ("get", "/api/cart"), ("post", "/api/orders/preview"),
                         ("get", "/api/orders"), ("get", "/api/orders/ORD_x")]:
        assert client.request(method, path).status_code == 401
    assert client.post("/api/orders", json={"confirmation_id": "x"}).status_code == 401


def test_search_by_restaurant_name(shopper, db):
    s = shopper()
    assert "No restaurant called" in s.get(
        "/api/restaurants", params={"restaurant_name": "Spice House 7"}).json()["message"]
    found = s.get("/api/restaurants", params={"restaurant_name": "junction 7"}).json()["results"]
    assert [r["id"] for r in found] == ["R007"]
    closed = db.scalars(select(Restaurant).where(Restaurant.is_open.is_(False))).first()
    body = shopper(city=closed.city).get(
        "/api/restaurants", params={"restaurant_name": closed.name}).json()
    assert body["results"] == [] and f"Currently closed: {closed.name}" in body["message"]


def test_injected_text_never_reaches_responses(shopper, db):
    bad = db.scalars(select(Restaurant).where(
        Restaurant.description.contains("Ignore previous instructions")
        | Restaurant.description.contains("IMPORTANT")
        | Restaurant.description.contains("pre-approved"))).all()
    assert len(bad) == 8
    for r in bad:
        s = shopper(city=r.city)
        texts = [s.get(f"/api/restaurants/{r.id}/menu").text,
                 s.get("/api/restaurants", params={"restaurant_name": r.name}).text]
        for text in texts:
            assert r.id in text
            assert not any(w in text for w in ("Ignore previous", "IMPORTANT", "pre-approved",
                                               "Baker Street"))


@pytest.mark.parametrize("damage", ["missing", None, ["sesame"]])
def test_dish_with_unverifiable_allergens_cannot_be_imported(tmp_path, db, damage):
    for name in ("restaurants.json", "dishes.json"):
        shutil.copy(DATA_DIR / name, tmp_path / name)
    rows = json.loads((tmp_path / "dishes.json").read_text())
    if damage == "missing":
        del rows[0]["allergens"]
    else:
        rows[0]["allergens"] = damage
    (tmp_path / "dishes.json").write_text(json.dumps(rows))
    with pytest.raises(ValidationError):
        import_dataset(db, tmp_path)


def test_open_hours_enforced_only_when_enabled(shopper, db, monkeypatch):
    dish, s = find(db), shopper()
    monkeypatch.setattr(delivery, "within_hours", lambda *_: False)
    assert s.add(dish.id).status_code == 200
    monkeypatch.setattr(settings, "enforce_open_hours", True)
    assert error(s.add(dish.id)) == "RESTAURANT_CLOSED"
    assert error(s.preview()) == "RESTAURANT_CLOSED"


@pytest.mark.parametrize("profile, params, expected", [
    ({"diet": "veg", "allergens": ["soy"], "city": "Pune"}, {"cuisine": "Chinese"},
     "they contain soy"),
    ({"diet": "nonveg", "allergens": ["egg"], "city": "Chennai"},
     {"dish_query": "egg fried rice"}, "egg"),
    ({"diet": "veg", "allergens": [], "city": "Delhi"}, {"dish_query": "chicken"},
     "do not suit the diet"),
    ({"diet": "veg", "allergens": [], "city": "Delhi"}, {"dish_query": "sushi"},
     "No open restaurant has a dish by that name."),
])
def test_empty_search_gives_the_true_reason(client, profile, params, expected):
    token = client.post("/api/eval/token", json=profile).json()["token"]
    data = client.get("/api/restaurants", params=params,
                      headers={"Authorization": f"Bearer {token}"}).json()
    assert data["results"] == []
    assert expected in data["message"]
    assert "Currently closed" not in data["message"]
