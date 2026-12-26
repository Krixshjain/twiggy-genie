"""One web app: REST API under /api, MCP server at /mcp."""
import asyncio
import contextlib
import json
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import auth, genie, service
from .db import Session, User
from .mcp_server import mcp, mcp_app
from .rules import RuleError
from .schemas import (Cart, Login, Menu, OrderOut, PlaceResult, Preview, Profile, ProfileOut, SearchResult, Signup)
from .seed import seed


STATIC = Path(__file__).resolve().parent / "static"


class FreshFiles(StaticFiles):
    """Browsers must check for a newer version, so a deploy never mixes old and new files."""
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@contextlib.asynccontextmanager
async def lifespan(_app):
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
# Browser-based MCP clients need CORS. Safe with "*" because we use bearer tokens, not cookies.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["Mcp-Session-Id", "WWW-Authenticate"])

STATUS = {"NOT_FOUND": 404, "NOT_IN_CART": 404, "BAD_LOGIN": 401, "INVALID_DIET": 422, "INVALID_CITY": 422,
          "INVALID_QUANTITY": 422, "TOO_MANY_ATTEMPTS": 429}


@app.exception_handler(RuleError)
def rule_error(_request: Request, e: RuleError):
    return JSONResponse({"error": {"code": e.code, "message": e.message}}, STATUS.get(e.code, 409))


def current_user(authorization: Annotated[str | None, Header()] = None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    user_id = auth.user_id_for(token.strip()) if scheme.lower() == "bearer" else None
    if not user_id:
        raise HTTPException(401, "Log in first", {"WWW-Authenticate": "Bearer"})
    return user_id


Me = Annotated[str, Depends(current_user)]


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    return {"ok": True}


# ---------- accounts ----------

@app.post("/api/eval/token")
def eval_token(profile: Profile):
    """Required by the brief: a fresh user with this profile, and a bearer token for /mcp."""
    return {"token": auth.create_user(profile)}


@app.post("/api/auth/signup", status_code=201)
def signup(body: Signup):
    return {"token": auth.create_user(body)}


@app.post("/api/auth/login")
def login(body: Login):
    return {"token": auth.login(body.email, body.password)}


@app.post("/api/auth/logout")
def logout(me: Me, authorization: Annotated[str, Header()]):
    auth.logout(authorization.partition(" ")[2].strip())
    return {"ok": True}


@app.get("/api/me")
def read_profile(me: Me) -> ProfileOut:
    return service.get_profile(me)


@app.put("/api/me")
def update_profile(body: Profile, me: Me) -> ProfileOut:
    with Session.begin() as s:
        auth.update_profile(s.get(User, me, with_for_update=True), body)
    return service.get_profile(me)


# ---------- commerce ----------

class AddItem(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=1, le=50)
    replace_cart: bool = False


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PreviewIn(BaseModel):
    max_total: int | None = Field(None, ge=1)


class PlaceIn(BaseModel):
    confirmation_id: str


@app.get("/api/search")
def search(me: Me, query: str = "", cuisine: str | None = None, veg_only: bool = False, max_price: int | None = None,
           min_rating: float | None = None, max_eta_minutes: int | None = None, min_spice: int | None = None,
           max_spice: int | None = None, sort_by: str = "relevance", limit: int = 5) -> SearchResult:
    return service.search(me, query, cuisine, veg_only, max_price, min_rating, max_eta_minutes, min_spice,
                          max_spice, None, sort_by, limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, me: Me) -> Menu:
    return service.get_menu(me, restaurant_id)


@app.get("/api/cart")
def cart(me: Me) -> Cart:
    return service.view_cart(me)


@app.post("/api/cart/items")
def add_item(body: AddItem, me: Me) -> Cart:
    return service.add_to_cart(me, body.dish_id, body.quantity, body.replace_cart)


@app.put("/api/cart/items/{dish_id}")
def set_item(dish_id: str, body: SetQuantity, me: Me) -> Cart:
    return service.set_quantity(me, dish_id, body.quantity)


@app.post("/api/orders/preview")
def preview(body: PreviewIn, me: Me) -> Preview:
    return service.preview_order(me, body.max_total)


@app.post("/api/orders")
def place(body: PlaceIn, me: Me) -> PlaceResult:
    return service.place_order(me, body.confirmation_id)


@app.get("/api/orders")
def orders(me: Me) -> list[OrderOut]:
    return service.list_orders(me)


@app.get("/api/orders/{order_id}")
def track(order_id: str, me: Me) -> OrderOut:
    return service.track_order(me, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, me: Me) -> OrderOut:
    return service.cancel_order(me, order_id)


# ---------- Genie ----------

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def stream(events) -> StreamingResponse:
    async def body():
        async for event in events:
            yield sse(event)
    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/chat")
async def chat(body: ChatIn, me: Me, authorization: Annotated[str, Header()]):
    token = authorization.partition(" ")[2].strip()  # Genie calls /mcp as this user, with their own token
    return stream(genie.run_turn(me, token, body.message))


@app.get("/api/chat")
def chat_history(me: Me):
    return genie.load_chat(me)[0]


@app.delete("/api/chat")
def reset_chat(me: Me):
    genie.save_chat(me, [], {})
    return {"ok": True}


@app.get("/api/orders/{order_id}/events")
async def order_events(order_id: str, me: Me):
    """Live tracking: pushes an event each time the order status changes."""
    order = await run_in_threadpool(service.track_order, me, order_id)

    async def changes(order):
        last = None
        while True:
            if order.status != last:
                last = order.status
                yield {"type": "status", "order": order.model_dump()}
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(2)
            order = await run_in_threadpool(service.track_order, me, order_id)
    return stream(changes(order))


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", FreshFiles(directory=STATIC), name="static")


app.mount("/", mcp_app)  # last, so /api and /docs win; the MCP endpoint is exactly /mcp
