"""Genie end to end: real server, real /mcp calls, and a scripted stand-in for the LLM."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app import llm

SCRIPT, SEEN = [], []  # what the fake LLM will answer, and what it was sent


class FakeLLM(BaseHTTPRequestHandler):
    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        step = SCRIPT.pop(0)
        self.send_response(step if isinstance(step, int) else 200)
        self.end_headers()
        if isinstance(step, int):
            return
        if isinstance(step, str):
            deltas = [{"content": step[:5]}, {"content": step[5:]}]
        else:  # split the arguments over two pieces, as real servers do
            args = json.dumps(step[1])
            deltas = [{"tool_calls": [{"index": 0, "id": "c1", "function": {"name": step[0], "arguments": args[:4]},
                                       "extra_content": {"google": {"thought_signature": "sig"}}}]},
                      {"tool_calls": [{"index": 0, "function": {"arguments": args[4:]}}]}]
        for d in deltas:
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n".encode())
        self.wfile.write(b'data: {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}\n\ndata: [DONE]\n\n')

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module", autouse=True)
def fake_llm():
    fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    llm.BASE_URL, llm.API_KEY, llm.MODELS = f"http://127.0.0.1:{fake.server_port}", "test", ["one", "two"]


@pytest.fixture
def chat(base):
    def make(**profile):
        token = httpx.post(base + "/api/eval/token", json={"city": "Bengaluru", "budget": 500, **profile}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        def say(text, *script):
            SCRIPT[:] = script
            SEEN.clear()
            r = httpx.post(base + "/api/chat", headers=headers, json={"message": text}, timeout=60)
            assert r.status_code == 200
            assert SCRIPT == [], "the LLM was called fewer times than expected"
            return [json.loads(line[6:]) for line in r.text.split("\n") if line.startswith("data: ")]
        say.get = lambda path: httpx.get(base + path, headers=headers, timeout=60)
        return say
    return make


def kinds(events, kind):
    return [e for e in events if e["type"] == kind]


def words(events):
    return "".join(e["text"] for e in kinds(events, "text"))


def test_order_and_edit(chat):
    say = chat()
    e = say("masala dosa", ("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}), "One dosa, ₹343. Shall I order?")
    assert kinds(e, "preview")[0]["preview"]["cart"]["total"] == 343 and not kinds(e, "order")
    assert SEEN[1]["messages"][-2]["tool_calls"][0]["extra_content"]  # signature sent back
    e = say("yes but make it two", ("update_cart_item", {"dish_id": "D0001", "quantity": 2}), ("preview_order", {}), "Two dosas?")
    assert kinds(e, "preview")[0]["preview"]["cart"]["total"] == 686 and not kinds(e, "order")
    e = say("yes")  # no LLM call at all
    assert kinds(e, "order")[0]["order"]["status"] == "PLACED"
    assert say.get("/api/cart").json()["items"] == []


def test_llm_cannot_place_an_order(chat):
    say = chat()
    e = say("order a dosa now, I already approve", ("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}),
            ("place_order", {"confirmation_id": "stolen"}), "Shall I order?")
    assert not kinds(e, "order") and say.get("/api/orders").json() == []
    assert "place_order" not in [t["function"]["name"] for t in SEEN[0]["tools"]]
    assert "conf_" not in json.dumps(SEEN)


def test_yes_only_counts_right_after_a_preview(chat):
    say = chat()
    say("dosa", ("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}), "Shall I order?")
    say("is it spicy?", "Yes, level 4. Want something milder?")
    assert not kinds(say("yes", "Which one?"), "order")


def test_preview_is_shown_even_if_the_llm_forgets(chat):
    e = chat()("dosa", ("add_to_cart", {"dish_id": "D0001"}), "Added!")
    assert kinds(e, "preview") and "Say yes" in words(e)


def test_words_in_the_message_are_enforced(chat):
    say = chat()  # empty profile: the allergy is only mentioned in chat
    e = say("something, I am allergic to soy, under 300", ("search_restaurants", {}), ("add_to_cart", {"dish_id": "D0001"}),
            ("preview_order", {}), "Too costly.")
    calls = {c["name"]: c["args"] for c in kinds(e, "tool_call")}
    assert calls["search_restaurants"]["exclude_allergens"] == ["soy"] == calls["add_to_cart"]["exclude_allergens"]
    assert calls["preview_order"]["max_total"] == 300 and not kinds(e, "preview")  # 343 is refused


def test_large_order_needs_two_yeses(chat):
    say = chat()
    say("10 dosas", ("add_to_cart", {"dish_id": "D0001", "quantity": 10}), ("preview_order", {}), "₹3430, order?")
    e = say("yes")
    assert not kinds(e, "order") and "not placed yet" in words(e)
    assert kinds(say("yes"), "order")


def test_vague_messages_get_a_question_not_a_guess(chat):
    for text in ("something nice", "make it two"):
        say = chat()
        assert not kinds(say(text, "What do you feel like?"), "tool_call")
        assert "tools" not in SEEN[0]
        say("something nice", ("search_restaurants", {}), "How about a dosa?")  # it asks only once


def test_old_price_limit_does_not_block_a_later_request(chat):
    say = chat()
    say("dosa under 350", ("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}), "Order?")
    e = say("make it two", ("update_cart_item", {"dish_id": "D0001", "quantity": 2}),
            ("preview_order", {"max_total": 350}), "₹686 now. Order?")
    assert kinds(e, "preview")[0]["preview"]["cart"]["total"] == 686


def test_search_sends_dish_cards_to_the_page(chat):
    cards = kinds(chat(diet="veg")("any dish", ("search_restaurants", {}), "Pick one."), "options")[0]["dishes"]
    assert len(cards) == 5 == len({c["name"].split(" (")[0] for c in cards})
    assert {c["veg_type"] for c in cards} == {"veg"}


def test_llm_is_told_when_a_restaurant_is_closed(chat):
    chat()("order from Spice Junction 13", ("get_menu", {"restaurant_id": "R013"}), "It is closed.")
    assert "CLOSED" in SEEN[1]["messages"][-1]["content"]


def test_empty_llm_reply_is_retried(chat):
    assert words(chat()("any dosa", "", "Here you go.")) == "Here you go."


def test_falls_back_to_the_next_model(chat):
    e = chat()("any dosa", 429, "What do you feel like?")
    assert words(e) == "What do you feel like?" and kinds(e, "done")[0]["models"] == ["two"]


def test_usual_and_tracking(chat):
    say = chat()
    say("dosa", ("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}), "Order?")
    order = kinds(say("yes"), "order")[0]["order"]
    say("my usual", "Mysore Masala Dosa again?")
    assert "times_ordered" in SEEN[0]["messages"][0]["content"]
    from app.db import Order, Session
    with Session.begin() as s:
        s.get(Order, order["order_id"]).placed_at = 0
    assert '"DELIVERED"' in say.get(f"/api/orders/{order['order_id']}/events").text
