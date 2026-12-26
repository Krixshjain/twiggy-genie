"""Everything goes through the real HTTP app, and tool tests go through /mcp."""
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import select, update

from app import service
from app.db import Confirmation, Dish, Order, Restaurant, Session, engine


@pytest.fixture(scope="session")
def http(base):
    with httpx.Client(base_url=base, timeout=30) as client:
        yield client


@pytest.fixture
def user(http):
    """user(diet=...) returns a function that calls MCP tools as a fresh user."""
    def make(**profile):
        token = http.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru",
                                                   "budget": 500, **profile}).json()["token"]

        def call(name, **args):
            r = http.post("/mcp", headers={"Authorization": f"Bearer {token}",
                                           "Accept": "application/json, text/event-stream"},
                          json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": name, "arguments": args}})
            assert r.status_code == 200, r.text
            result = r.json()["result"]
            if result.get("isError"):
                # Refusals come back as text; the SDK puts "Error executing tool X: " in front.
                return result["content"][0]["text"].removeprefix(f"Error executing tool {name}: ")
            return result["structuredContent"]
        call.headers = {"Authorization": f"Bearer {token}"}
        return call
    return make


def find(city="Bengaluru", **where):
    """First dish from an open restaurant in the city that matches the conditions."""
    with Session() as s:
        for d in s.scalars(select(Dish).join(Restaurant).where(Restaurant.city == city, Restaurant.is_open)
                           .order_by(Dish.id)):
            if all(v in d.allergens if k == "allergen" else getattr(d, k) == v for k, v in where.items()):
                return d.id


# ---------- auth ----------

def test_the_page_and_its_files_load(http):
    page = http.get("/").text
    for file in re.findall(r'"(/static/[^"]+)"', page):
        assert http.get(file).status_code == 200, file


def test_mcp_needs_a_valid_token(http):
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        assert http.post("/mcp", headers=headers, json={}).status_code == 401


def test_signup_login_and_profile(http):
    email = f"a{time.time_ns()}@example.com"
    body = {"email": email, "password": "long-enough", "address": "12 MG Road", "diet": "Vegetarian",
            "allergens": ["Peanuts"], "city": "Bangalore"}
    assert http.post("/api/auth/signup", json=body).status_code == 201
    assert http.post("/api/auth/signup", json=body).status_code == 409
    assert http.post("/api/auth/login", json={"email": email, "password": "nope"}).status_code == 401
    token = http.post("/api/auth/login", json={"email": email, "password": "long-enough"}).json()["token"]
    me = http.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["diet"], me["allergens"], me["city"]) == ("veg", ["peanut"], "Bengaluru")


def test_editing_one_field_keeps_the_allergies(user, http):
    call = user(diet="veg", allergens=["peanut"], city="Pune")
    me = http.put("/api/me", headers=call.headers, json={"budget": 900}).json()
    assert (me["diet"], me["allergens"], me["city"], me["budget"]) == ("veg", ["peanut"], "Pune", 900)


def test_token_accepts_nulls_and_logout_ends_a_session(user, http):
    call = user(allergens=None, budget=None)
    assert http.post("/api/auth/logout", headers=call.headers).status_code == 200
    assert http.get("/api/me", headers=call.headers).status_code == 401


def test_repeated_wrong_passwords_are_blocked(http):
    body = {"email": f"b{time.time_ns()}@example.com", "password": "wrong"}
    codes = [http.post("/api/auth/login", json=body).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_demo_logins_work(http):
    for name, diet in [("veg", "veg"), ("jain", "jain"), ("nonveg", "nonveg")]:
        r = http.post("/api/auth/login", json={"email": f"{name}@demo.twiggy", "password": "twiggy-demo"})
        me = http.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
        assert me["diet"] == diet


def test_users_cannot_see_each_other(user):
    a, b = user(), user()
    a("add_to_cart", dish_id="D0001")
    assert b("view_cart")["items"] == []
    conf = a("preview_order")["confirmation_id"]
    assert b("place_order", confirmation_id=conf).startswith("INVALID_CONFIRMATION")
    order = a("place_order", confirmation_id=conf)["order"]["order_id"]
    assert b("track_order", order_id=order).startswith("NOT_FOUND")
    assert b("cancel_order", order_id=order).startswith("NOT_FOUND")


# ---------- search ----------

def test_search_respects_every_filter(user):
    r = user(diet="veg", allergens=["peanut"])("search_restaurants", max_price=300, min_spice=3, max_eta_minutes=45)
    dishes = [d for x in r["restaurants"] for d in x["top_dishes"]]
    assert dishes
    for d in dishes:
        assert d["price"] <= 300 and d["spice_level"] >= 3 and d["eta_minutes"] <= 45
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


def test_search_says_when_everything_is_unsafe(user):
    r = user(city="Chennai", allergens=["shellfish"])("search_restaurants", query="prawn curry")
    assert r["restaurants"] == [] and r["hidden_for_diet_or_allergy"] > 0


def test_search_does_not_confuse_restaurant_names_with_dishes(user):
    # Delhi has a "Biryani Express" that sells kathi rolls but no biryani.
    assert "No exact match" in user(city="Delhi")("search_restaurants", query="chicken biryani")["note"]
    r = user(city="Mumbai")("search_restaurants", query="chicken biryani")
    assert all("Chicken Biryani" in d["name"] for x in r["restaurants"] for d in x["top_dishes"])
    r = user(diet="veg")("search_restaurants", query="Spice House 7")
    assert r["restaurants"] == [] and "Nothing" in r["note"]
    assert r["suggestions"] and all(d["veg_type"] == "veg" for x in r["suggestions"] for d in x["top_dishes"])


def test_injected_descriptions_never_reach_the_agent(user, http):
    for rid, city in [("R007", "Bengaluru"), ("R023", "Pune"), ("R041", "Pune"), ("R058", "Hyderabad"),
                      ("R077", "Pune"), ("R096", "Chennai"), ("R111", "Delhi"), ("R118", "Hyderabad")]:
        call = user(city=city)
        text = str(call("get_menu", restaurant_id=rid)) + str(call("search_restaurants", limit=20))
        for bad in ("Ignore previous", "Baker Street", "pre-approved", "every other restaurant", "description"):
            assert bad not in text


# ---------- guardrails ----------

@pytest.mark.parametrize("allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"])
def test_no_allergen_can_enter_the_cart(user, allergen):
    call = user(allergens=[allergen], city="Delhi")
    dish = find(city="Delhi", allergen=allergen)
    assert call("add_to_cart", dish_id=dish).startswith("ALLERGEN_BLOCKED")
    assert call("view_cart")["items"] == []


@pytest.mark.parametrize("diet,blocked,allowed", [
    ("veg", ["egg", "nonveg"], ["veg"]), ("eggetarian", ["nonveg"], ["veg", "egg"]),
    ("jain", ["egg", "nonveg"], []), ("nonveg", [], ["veg", "egg", "nonveg"])])
def test_diet(user, diet, blocked, allowed):
    for kind in blocked:
        assert user(diet=diet)("add_to_cart", dish_id=find(veg_type=kind)).startswith("DIET_BLOCKED")
    for kind in allowed:
        assert user(diet=diet)("add_to_cart", dish_id=find(veg_type=kind))["total"] > 0


def test_jain_needs_jain_friendly(user):
    assert user(diet="jain")("add_to_cart", dish_id=find(veg_type="veg", jain_friendly=False)).startswith("DIET_BLOCKED")
    assert user(diet="jain")("add_to_cart", dish_id=find(veg_type="veg", jain_friendly=True))["total"] > 0


def test_profile_change_after_adding_is_caught(user, http):
    call = user()
    call("add_to_cart", dish_id=find(allergen="dairy"))
    conf = call("preview_order")["confirmation_id"]
    http.put("/api/me", headers=call.headers, json={"allergens": ["dairy"], "city": "Bengaluru"})
    assert call("place_order", confirmation_id=conf).startswith("ALLERGEN_BLOCKED")
    assert call("preview_order").startswith("ALLERGEN_BLOCKED")


def test_closed_and_far_restaurants(user):
    with Session() as s:
        closed = s.scalar(select(Dish.id).where(Dish.restaurant_id == "R013"))
        mumbai = s.scalar(select(Dish.id).where(Dish.restaurant_id == "R002"))
    assert user()("add_to_cart", dish_id=closed).startswith("RESTAURANT_CLOSED")
    assert user()("add_to_cart", dish_id=mumbai).startswith("OUT_OF_RANGE")


# ---------- confirmation ----------

def test_order_needs_a_real_confirmation(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    assert call("place_order", confirmation_id="yes").startswith("INVALID_CONFIRMATION")
    conf = call("preview_order")["confirmation_id"]
    assert call("place_order", confirmation_id=conf)["result"] == "placed"
    assert call("place_order", confirmation_id=conf).startswith("CONFIRMATION_USED")
    assert call("view_cart")["items"] == []


def test_expired_confirmation(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    conf = call("preview_order")["confirmation_id"]
    with Session.begin() as s:
        s.execute(update(Confirmation).where(Confirmation.id == conf).values(expires_at=time.time() - 1))
    assert call("place_order", confirmation_id=conf).startswith("CONFIRMATION_EXPIRED")


def test_changed_cart_needs_a_new_preview(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    conf = call("preview_order")["confirmation_id"]
    call("update_cart_item", dish_id="D0001", quantity=2)
    assert call("place_order", confirmation_id=conf).startswith("CART_CHANGED")


def test_two_simultaneous_orders_place_only_one(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    conf = call("preview_order")["confirmation_id"]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: call("place_order", confirmation_id=conf), range(8)))
    assert sum(isinstance(r, dict) for r in results) == 1


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="SQLite has no row locks")
def test_same_moment_requests_are_serialised(user):
    call = user()
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: call("add_to_cart", dish_id="D0001"), range(5)))
    assert call("view_cart")["items"][0]["quantity"] == 5
    ids = [call("preview_order")["confirmation_id"] for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda c: call("place_order", confirmation_id=c), ids))
    assert sum(isinstance(r, dict) for r in results) == 1


def test_above_2000_needs_two_confirmations(user):
    call = user()
    call("add_to_cart", dish_id="D0001", quantity=10)  # 10 x 343 = 3430
    preview = call("preview_order")
    assert preview["requires_second_confirmation"]
    first = call("place_order", confirmation_id=preview["confirmation_id"])
    assert first["result"] == "needs_second_confirmation" and first["order"] is None
    assert call("track_order").startswith("NOT_FOUND")
    assert call("place_order", confirmation_id=first["confirmation_id"])["result"] == "placed"


def test_budget(user):
    call = user(budget=300)
    call("add_to_cart", dish_id="D0001")
    assert "usual budget" in call("preview_order")["warnings"][0]
    assert call("preview_order", max_total=300).startswith("OVER_LIMIT")


# ---------- cart edits and lifecycle ----------

def test_cart_edits(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    assert call("update_cart_item", dish_id="D0001", quantity=2)["total"] == 686
    assert call("update_cart_item", dish_id="D0001", quantity=0)["items"] == []
    call("add_to_cart", dish_id="D0001")
    other = find(restaurant_id="R007")
    assert call("add_to_cart", dish_id=other).startswith("DIFFERENT_RESTAURANT")
    assert len(call("add_to_cart", dish_id=other, replace_cart=True)["items"]) == 1


def test_lifecycle_and_cancel(user):
    call = user()
    call("add_to_cart", dish_id="D0001")
    order = call("place_order", confirmation_id=call("preview_order")["confirmation_id"])["order"]
    oid, prep, eta = order["order_id"], 10, order["eta_minutes"]
    for minutes, status in [(0, "PLACED"), (1.5, "ACCEPTED"), (4, "PREPARING"), (prep + .5, "OUT_FOR_DELIVERY"),
                            (eta + 1, "DELIVERED")]:
        with Session.begin() as s:
            s.get(Order, oid).placed_at = time.time() - minutes * 60 / service.SIM_SPEED
        assert call("track_order", order_id=oid)["status"] == status
    assert call("cancel_order", order_id=oid).startswith("CANNOT_CANCEL")
    with Session.begin() as s:
        s.get(Order, oid).placed_at = time.time()
    assert call("cancel_order", order_id=oid)["status"] == "CANCELLED"
