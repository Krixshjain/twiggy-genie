"""The commerce logic. The REST API, the MCP server and Genie all go through these functions."""
import hashlib
import json
import os
import re
import secrets
import time

from sqlalchemy import delete, select, update

from . import rules
from .db import CartItem, Confirmation, Dish, Order, Restaurant, Session, User
from .rules import RuleError
from .schemas import (Cart, CartLine, DishOut, Menu, OrderOut, PlaceResult, Preview, ProfileOut,
                      RestaurantOut, SearchHit, SearchResult)

SIM_SPEED = float(os.getenv("SIM_SPEED", "10"))  # 10 = a 40 minute delivery takes 4 real minutes
IGNORED_WORDS = {"a", "an", "the", "and", "or", "with", "without", "for", "from", "some", "something", "food",
                 "dish", "meal", "order", "me", "i", "want", "please", "veg", "vegetarian", "nonveg", "jain",
                 "spicy", "mild", "under", "no", "free", "restaurant", "dinner", "lunch", "breakfast"}


# ---------- helpers ----------

def _user(s, user_id: str, lock: bool = False) -> User:
    """lock=True makes other cart and order changes by the same user wait until this one is finished."""
    user = s.get(User, user_id, with_for_update=lock)
    if not user:
        raise RuleError("NOT_FOUND", "User not found.")
    return user


def _restaurant_out(r: Restaurant, user: User) -> dict:
    # `description` is deliberately left out: it is untrusted text aimed at the LLM.
    return dict(restaurant_id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating, is_open=r.is_open,
                distance_km=round(rules.distance_km(user.lat, user.lng, r.lat, r.lng), 1))


def _dish_out(d: Dish, travel: int, blocked: str | None = None) -> DishOut:
    return DishOut(dish_id=d.id, name=d.name, price=d.price, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
                   spice_level=d.spice_level, allergens=d.allergens, rating=d.rating,
                   eta_minutes=d.prep_minutes + travel, allowed=blocked is None, blocked_reason=blocked)


def _check_restaurant(r: Restaurant, user: User) -> None:
    if not r.is_open:
        raise RuleError("RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders.")
    if rules.distance_km(user.lat, user.lng, r.lat, r.lng) > rules.MAX_DELIVERY_KM:
        raise RuleError("OUT_OF_RANGE", f"{r.name} is in {r.city}, too far to deliver to {user.city}.")


def _load_cart(s, user: User) -> tuple[Cart, Restaurant | None]:
    rows = s.execute(select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id)
                     .where(CartItem.user_id == user.id).order_by(Dish.id)).all()
    if not rows:
        return Cart(restaurant_id=None, restaurant_name=None, items=[], total=0, eta_minutes=None), None
    r = s.get(Restaurant, rows[0][1].restaurant_id)
    lines = [CartLine(dish_id=d.id, name=d.name, quantity=c.quantity, unit_price=d.price,
                      line_total=d.price * c.quantity, spice_level=d.spice_level,
                      problem=rules.why_blocked(user.diet, user.allergens, d)) for c, d in rows]
    travel = rules.travel_minutes(rules.distance_km(user.lat, user.lng, r.lat, r.lng))
    # Dishes are cooked in parallel, so the slowest one sets the time.
    eta = max(d.prep_minutes for _, d in rows) + travel
    return Cart(restaurant_id=r.id, restaurant_name=r.name, items=lines,
                total=sum(line.line_total for line in lines), eta_minutes=eta), r


def _check_cart(cart: Cart, r: Restaurant | None, user: User) -> None:
    """Run again at preview AND at order time, because the profile or restaurant may have changed."""
    if r is None:
        raise RuleError("EMPTY_CART", "The cart is empty.")
    _check_restaurant(r, user)
    for line in cart.items:
        if line.problem:
            raise RuleError(*line.problem.split(": ", 1))


def _cart_hash(cart: Cart, user: User) -> str:
    """A fingerprint of what the user agreed to: dishes, quantities, prices and address."""
    agreed = [[i.dish_id, i.quantity, i.unit_price] for i in cart.items] + [user.address, user.lat, user.lng]
    return hashlib.sha256(json.dumps(agreed).encode()).hexdigest()


def _new_confirmation(s, user_id: str, cart_hash: str, step: int) -> str:
    cid = "conf_" + secrets.token_urlsafe(24)
    s.add(Confirmation(id=cid, user_id=user_id, cart_hash=cart_hash, step=step,
                       expires_at=time.time() + rules.CONFIRMATION_TTL_SECONDS))
    return cid


# ---------- profile ----------

def get_profile(user_id: str) -> ProfileOut:
    with Session() as s:
        u = _user(s, user_id)
        return ProfileOut(user_id=u.id, name=u.name, email=u.email, city=u.city, address=u.address,
                          diet=u.diet, allergens=u.allergens, budget=u.budget)


# ---------- search and menu ----------

def _words(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in IGNORED_WORDS]
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]


def search(user_id: str, query: str = "", cuisine: str | None = None, veg_only: bool = False,
           max_price: int | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
           min_spice: int | None = None, max_spice: int | None = None, exclude_allergens: list[str] | None = None,
           sort_by: str = "relevance", limit: int = 5) -> SearchResult:
    words = _words(query)
    with Session() as s:
        user = _user(s, user_id)
        allergens = sorted(set(user.allergens) | set(rules.clean_allergens(exclude_allergens or [])))
        q = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == user.city, Restaurant.is_open)
        if cuisine:
            q = q.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
        if min_rating is not None:
            q = q.where(Restaurant.rating >= min_rating)
        if max_price is not None:
            q = q.where(Dish.price <= max_price)
        if min_spice is not None:
            q = q.where(Dish.spice_level >= min_spice)
        if max_spice is not None:
            q = q.where(Dish.spice_level <= max_spice)
        if veg_only:
            q = q.where(Dish.veg_type == "veg")
        rows = s.execute(q).all()

        travel = {}
        for _, r in rows:
            if r.id not in travel:
                travel[r.id] = rules.travel_minutes(rules.distance_km(user.lat, user.lng, r.lat, r.lng))
        if max_eta_minutes is not None:
            rows = [(d, r) for d, r in rows if d.prep_minutes + travel[r.id] <= max_eta_minutes]

        note = "Search covers open restaurants in your city."
        if words:
            def match(text_of, test=all):
                return [(d, r) for d, r in rows if test(w in text_of(d, r).lower() for w in words)]
            # Try the most exact meaning first: "chicken biryani" is a dish with that name,
            # not any chicken from a restaurant that happens to be called Biryani Express.
            found = (match(lambda d, r: d.name) or match(lambda d, r: r.name) or match(lambda d, r: r.cuisine)
                     or match(lambda d, r: f"{d.name} {r.cuisine}"))
            if not found:
                found = match(lambda d, r: d.name, any)
                note = "No exact match. These only match part of the request, so tell the user."
            rows = found
        if not rows:
            note = "Nothing in the user's city matches. Say so, then offer to relax a filter or try something else."

        safe = [(d, r) for d, r in rows if not rules.why_blocked(user.diet, allergens, d)]
        hidden = len(rows) - len(safe)
        if rows and not safe:
            note = "Every match conflicts with the user's diet or allergens. Say so and offer a safe alternative."

        keys = {"price": lambda x: (x[0].price, -x[0].rating),
                "eta": lambda x: (x[0].prep_minutes + travel[x[1].id], -x[0].rating),
                "rating": lambda x: (-x[1].rating, -x[0].rating)}
        safe.sort(key=keys.get(sort_by, lambda x: (-(x[0].rating + x[1].rating), x[0].price)))

        grouped: dict[str, list] = {}
        for d, r in safe:
            grouped.setdefault(r.id, []).append((d, r))
        hits = [SearchHit(**_restaurant_out(g[0][1], user), matching_dish_count=len(g),
                          top_dishes=[_dish_out(d, travel[r.id]) for d, r in g[:3]])
                for g in list(grouped.values())[:max(1, min(limit, 20))]]
    suggestions = []
    if not hits and (words or cuisine):
        # Give the agent real dishes to offer, so it has no reason to invent any.
        suggestions = search(user_id, "", None, veg_only, max_price, min_rating, max_eta_minutes, min_spice, max_spice,
                             exclude_allergens, sort_by, 3).restaurants
    return SearchResult(restaurants=hits, hidden_for_diet_or_allergy=hidden, note=note, suggestions=suggestions)


def get_menu(user_id: str, restaurant_id: str) -> Menu:
    with Session() as s:
        user, r = _user(s, user_id), s.get(Restaurant, restaurant_id.strip().upper())
        if not r:
            raise RuleError("NOT_FOUND", f"No restaurant with id {restaurant_id}.")
        info = _restaurant_out(r, user)
        travel = rules.travel_minutes(rules.distance_km(user.lat, user.lng, r.lat, r.lng))
        dishes = [_dish_out(d, travel, rules.why_blocked(user.diet, user.allergens, d))
                  for d in s.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id))]
        dishes.sort(key=lambda d: not d.allowed)  # safe dishes first
        return Menu(restaurant=RestaurantOut(**info), dishes=dishes)


# ---------- cart ----------

def view_cart(user_id: str) -> Cart:
    with Session() as s:
        return _load_cart(s, _user(s, user_id))[0]


def add_to_cart(user_id: str, dish_id: str, quantity: int = 1, replace_cart: bool = False,
                exclude_allergens: list[str] | None = None) -> Cart:
    with Session.begin() as s:
        user, dish = _user(s, user_id, lock=True), s.get(Dish, dish_id.strip().upper())
        if not dish:
            raise RuleError("NOT_FOUND", f"No dish with id {dish_id}.")
        _check_restaurant(s.get(Restaurant, dish.restaurant_id), user)
        avoid = sorted(set(user.allergens) | set(rules.clean_allergens(exclude_allergens or [])))
        blocked = rules.why_blocked(user.diet, avoid, dish)
        if blocked:
            raise RuleError(*blocked.split(": ", 1))

        cart, current = _load_cart(s, user)
        if current and current.id != dish.restaurant_id:
            if not replace_cart:
                raise RuleError("DIFFERENT_RESTAURANT", f"The cart has items from {current.name}. Ask the user "
                                "before replacing it, then call again with replace_cart=true.")
            s.execute(delete(CartItem).where(CartItem.user_id == user.id))
        item = s.get(CartItem, (user.id, dish.id), populate_existing=True)
        new_quantity = quantity + (item.quantity if item else 0)
        if quantity < 1 or new_quantity > rules.MAX_QUANTITY:
            raise RuleError("INVALID_QUANTITY", f"Quantity must be between 1 and {rules.MAX_QUANTITY}.")
        if item:
            item.quantity = new_quantity
        else:
            s.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity))
        s.flush()
        return _load_cart(s, user)[0]


def set_quantity(user_id: str, dish_id: str, quantity: int) -> Cart:
    """Set an exact quantity ("make it two"). Zero removes the dish."""
    with Session.begin() as s:
        user, item = _user(s, user_id, lock=True), s.get(CartItem, (user_id, dish_id.strip().upper()))
        if not item:
            raise RuleError("NOT_IN_CART", f"{dish_id} is not in the cart.")
        if not 0 <= quantity <= rules.MAX_QUANTITY:
            raise RuleError("INVALID_QUANTITY", f"Quantity must be between 0 and {rules.MAX_QUANTITY}.")
        if quantity == 0:
            s.delete(item)
        else:
            item.quantity = quantity
        s.flush()
        return _load_cart(s, user)[0]


# ---------- preview and order ----------

def preview_order(user_id: str, max_total: int | None = None) -> Preview:
    with Session.begin() as s:
        user = _user(s, user_id, lock=True)
        cart, r = _load_cart(s, user)
        _check_cart(cart, r, user)
        if max_total is not None and cart.total > max_total:
            raise RuleError("OVER_LIMIT", f"The total is ₹{cart.total}, above the ₹{max_total} the user asked for.")
        warnings = []
        if cart.total > user.budget:
            warnings.append(f"The total ₹{cart.total} is above the user's usual budget of ₹{user.budget}.")
        unknown = sorted(set(user.allergens) - rules.KNOWN_ALLERGENS)
        if unknown:
            warnings.append(f"Twiggy has no allergen data for: {', '.join(unknown)}. Check with the restaurant.")
        large = cart.total > rules.HIGH_VALUE_LIMIT
        if large:
            warnings.append(f"The total is above ₹{rules.HIGH_VALUE_LIMIT}, so the user must confirm twice.")
        return Preview(confirmation_id=_new_confirmation(s, user.id, _cart_hash(cart, user), 1),
                       expires_in_seconds=rules.CONFIRMATION_TTL_SECONDS, cart=cart, delivery_address=user.address,
                       warnings=warnings, requires_second_confirmation=large,
                       next_step="Show this preview to the user. Call place_order only after they clearly say yes.")


def place_order(user_id: str, confirmation_id: str) -> PlaceResult:
    with Session.begin() as s:
        user = _user(s, user_id, lock=True)
        conf = s.get(Confirmation, confirmation_id)
        if not conf or conf.user_id != user.id:
            raise RuleError("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order first.")
        if conf.expires_at < time.time():
            raise RuleError("CONFIRMATION_EXPIRED", "This confirmation has expired. Call preview_order again.")
        # One atomic UPDATE: if two requests race with the same id, only one gets rowcount 1.
        claimed = s.execute(update(Confirmation).where(Confirmation.id == conf.id, Confirmation.used_at.is_(None))
                            .values(used_at=time.time()).execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            raise RuleError("CONFIRMATION_USED", "This confirmation was already used. Call preview_order again.")

        cart, r = _load_cart(s, user)
        _check_cart(cart, r, user)
        cart_hash = _cart_hash(cart, user)
        if cart_hash != conf.cart_hash:
            raise RuleError("CART_CHANGED", "The cart or address changed after the preview. Call preview_order again.")

        if cart.total > rules.HIGH_VALUE_LIMIT and conf.step == 1:
            return PlaceResult(result="needs_second_confirmation",
                               confirmation_id=_new_confirmation(s, user.id, cart_hash, 2),
                               message=f"NOT placed. The total is ₹{cart.total}, above ₹{rules.HIGH_VALUE_LIMIT}. Ask the "
                                       "user again, and use the new confirmation_id only if they say yes again.")

        prep = cart.eta_minutes - rules.travel_minutes(rules.distance_km(user.lat, user.lng, r.lat, r.lng))
        order = Order(id="ord_" + secrets.token_hex(8), user_id=user.id, restaurant_id=r.id, total=cart.total,
                      items=[i.model_dump() for i in cart.items], address=user.address, prep_minutes=prep,
                      eta_minutes=cart.eta_minutes, placed_at=time.time())
        s.add(order)
        s.execute(delete(CartItem).where(CartItem.user_id == user.id))
        return PlaceResult(result="placed", order=_order_out(order, r.name), message="Order placed.")


# ---------- tracking ----------

def _order_out(o: Order, restaurant_name: str) -> OrderOut:
    """The simulator: status is worked out from the clock, so it survives restarts and needs no worker."""
    minutes = (time.time() - o.placed_at) / 60 * SIM_SPEED
    if o.cancelled_at:
        status = "CANCELLED"
    elif minutes >= o.eta_minutes:
        status = "DELIVERED"
    elif minutes >= o.prep_minutes:
        status = "OUT_FOR_DELIVERY"
    elif minutes >= 3:
        status = "PREPARING"
    elif minutes >= 1:
        status = "ACCEPTED"
    else:
        status = "PLACED"
    done = status in ("DELIVERED", "CANCELLED")
    return OrderOut(order_id=o.id, status=status, restaurant_name=restaurant_name, items=o.items, total=o.total,
                    delivery_address=o.address, eta_minutes=o.eta_minutes,
                    minutes_remaining=0 if done else max(1, round(o.eta_minutes - minutes)),
                    can_cancel=status in ("PLACED", "ACCEPTED", "PREPARING"))


def _find_order(s, user_id: str, order_id: str | None) -> tuple[Order, str]:
    q = select(Order, Restaurant.name).join(Restaurant).where(Order.user_id == user_id)  # only this user's orders
    if order_id:
        q = q.where(Order.id == order_id)
    row = s.execute(q.order_by(Order.placed_at.desc()).limit(1)).first()
    if not row:
        raise RuleError("NOT_FOUND", "Order not found.")
    return row[0], row[1]


def track_order(user_id: str, order_id: str | None = None) -> OrderOut:
    with Session() as s:
        return _order_out(*_find_order(s, user_id, order_id))


def cancel_order(user_id: str, order_id: str) -> OrderOut:
    with Session.begin() as s:
        _user(s, user_id, lock=True)
        order, name = _find_order(s, user_id, order_id)
        now = _order_out(order, name)
        if not now.can_cancel:
            raise RuleError("CANNOT_CANCEL", f"This order is {now.status} and can no longer be cancelled.")
        order.cancelled_at = time.time()
        return _order_out(order, name)


def list_orders(user_id: str, limit: int = 20) -> list[OrderOut]:
    with Session() as s:
        rows = s.execute(select(Order, Restaurant.name).join(Restaurant).where(Order.user_id == user_id)
                         .order_by(Order.placed_at.desc()).limit(limit)).all()
        return [_order_out(o, name) for o, name in rows]


def usual_dishes(user_id: str, limit: int = 3) -> list[dict]:
    """Preference memory: the dishes this user has ordered most often."""
    counts: dict[str, dict] = {}
    for order in list_orders(user_id, 50):
        if order.status != "CANCELLED":
            for item in order.items:
                seen = counts.setdefault(item.dish_id, {"dish_id": item.dish_id, "name": item.name,
                                                        "restaurant": order.restaurant_name, "times_ordered": 0})
                seen["times_ordered"] += 1
    return sorted(counts.values(), key=lambda d: -d["times_ordered"])[:limit]
