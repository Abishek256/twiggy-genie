import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.database import normalise_url, utcnow
from app.domain import diet_allows, normalize_allergens
from app.models import AuthToken, Dish, Restaurant, User
from scripts.import_dataset import DATA_DIR, import_dataset

EVAL = {"diet": "veg", "allergens": ["peanuts"], "city": "Salem", "budget": 500}
ACCOUNT = {"name": "Asha", "email": "Asha@Example.com", "password": "s3cret-pass",
           "city": "bangalore", "diet": "jain", "allergens": ["Tree Nuts"]}


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def profile(client, token):
    return client.get("/api/profile", headers=auth(token)).json()


def test_import_matches_source_and_is_idempotent(db):
    import_dataset(db)
    assert db.scalar(select(func.count(Restaurant.id))) == 120
    assert db.scalar(select(func.count(Dish.id))) == 3000
    for row in json.loads((DATA_DIR / "dishes.json").read_text()):
        dish = db.get(Dish, row["id"])
        assert dish.allergens == sorted(row["allergens"])
        assert (dish.price, dish.veg_type, dish.jain_friendly) == (
            row["price"], row["veg_type"], row["jain_friendly"])


def test_eval_token_contract_from_the_brief(client, db):
    before = db.scalar(select(func.count(User.id)))
    first = client.post("/api/eval/token", json=EVAL)
    second = client.post("/api/eval/token", json=EVAL)
    assert first.status_code == 200 and set(first.json()) == {"token"}
    assert first.json()["token"] != second.json()["token"]
    assert db.scalar(select(func.count(User.id))) == before + 2
    p = profile(client, first.json()["token"])
    assert (p["diet"], p["allergens"], p["city"], p["default_budget"]) == (
        "veg", ["peanut"], "Salem", 500)


@pytest.mark.parametrize("change", [
    {"diet": "vegan"}, {"allergens": ["fish"]}, {"budget": -1}, {"city": ""},
    {"allergen": ["soy"]},
])
def test_eval_token_rejects_bad_input(client, change):
    assert client.post("/api/eval/token", json={**EVAL, **change}).status_code == 422


def test_users_are_isolated(client):
    a = client.post("/api/eval/token", json=EVAL).json()["token"]
    b = client.post("/api/eval/token", json={**EVAL, "diet": "nonveg"}).json()["token"]
    client.patch("/api/profile", headers=auth(a), json={"city": "Pune"})
    assert profile(client, a)["city"] == "Pune"
    assert (profile(client, b)["city"], profile(client, b)["diet"]) == ("Salem", "nonveg")


def test_register_login_logout(client, db):
    assert client.post("/api/auth/register", json=ACCOUNT).status_code == 201
    assert client.post("/api/auth/register", json=ACCOUNT).status_code == 409
    stored = db.scalar(select(User).where(User.email == "asha@example.com"))
    assert stored.password_hash.startswith("$argon2")
    creds = {"email": "asha@example.com", "password": ACCOUNT["password"]}
    assert client.post("/api/auth/login", json={**creds, "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login",
                       json={**creds, "email": "no@one.com"}).status_code == 401
    token = client.post("/api/auth/login", json=creds).json()["token"]
    assert db.scalar(select(AuthToken).where(AuthToken.token_hash == token)) is None
    p = profile(client, token)
    assert (p["city"], p["allergens"]) == ("Bengaluru", ["tree_nut"])
    assert client.post("/api/auth/logout", headers=auth(token)).status_code == 204
    assert client.get("/api/profile", headers=auth(token)).status_code == 401


def test_missing_invalid_and_expired_tokens(client, db):
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/profile", headers=auth("nope")).status_code == 401
    token = client.post("/api/eval/token", json=EVAL).json()["token"]
    for row in db.scalars(select(AuthToken)):
        row.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/profile", headers=auth(token)).status_code == 401


def test_profile_cannot_null_safety_fields(client):
    token = client.post("/api/eval/token", json=EVAL).json()["token"]
    r = client.patch("/api/profile", headers=auth(token), json={"allergens": None})
    assert r.status_code == 422


def test_allergen_normalisation():
    assert normalize_allergens(["Peanuts", "MILK", "nuts"]) == ["dairy", "peanut", "tree_nut"]
    with pytest.raises(ValueError):
        normalize_allergens(["sesame"])


@pytest.mark.parametrize("diet,veg_type,jain,allowed", [
    ("veg", "egg", False, False), ("veg", "nonveg", False, False),
    ("jain", "veg", False, False), ("jain", "veg", True, True),
    ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
    ("nonveg", "nonveg", False, True), ("unknown", "veg", True, False),
])
def test_diet_policy(diet, veg_type, jain, allowed):
    assert diet_allows(diet, veg_type, jain) is allowed


def test_hosted_database_urls_get_the_driver():
    for given in ("postgres://u:p@h/db", "postgresql://u:p@h/db"):
        assert normalise_url(given) == "postgresql+psycopg://u:p@h/db"
    assert normalise_url("sqlite:///./x.db") == "sqlite:///./x.db"
