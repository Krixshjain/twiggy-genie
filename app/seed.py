"""Create the tables, load the dataset once with its original ids, and add the demo logins."""
import json
from pathlib import Path

from sqlalchemy import insert, select, text

from .auth import create_user
from .db import Base, Dish, Restaurant, Session, User, engine
from .rules import RuleError
from .schemas import Signup

DATA = Path(__file__).resolve().parent.parent / "data"

# Public test logins for reviewers, listed in the README. They hold no real data.
DEMO_PASSWORD = "twiggy-demo"
DEMO_USERS = [
    dict(email="veg@demo.twiggy", name="Veg Demo", city="Bengaluru", diet="veg", allergens=["peanut"], address="12 MG Road"),
    dict(email="jain@demo.twiggy", name="Jain Demo", city="Mumbai", diet="jain", address="4 Marine Drive"),
    dict(email="nonveg@demo.twiggy", name="Nonveg Demo", city="Chennai", diet="nonveg", allergens=["shellfish"],
         address="7 Anna Salai"),
]


def seed() -> None:
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            # If two copies of the app start together, only one seeds at a time.
            conn.execute(text("SELECT pg_advisory_xact_lock(20261227)"))
        Base.metadata.create_all(conn)
        if conn.execute(select(Restaurant.id).limit(1)).first() is None:
            conn.execute(insert(Restaurant), json.loads((DATA / "restaurants.json").read_text("utf-8")))
            conn.execute(insert(Dish), json.loads((DATA / "dishes.json").read_text("utf-8")))
    with Session() as s:
        existing = set(s.scalars(select(User.email).where(User.email.in_([d["email"] for d in DEMO_USERS]))))
    for demo in DEMO_USERS:
        if demo["email"] not in existing:
            try:
                create_user(Signup(password=DEMO_PASSWORD, **demo))
            except RuleError:
                pass  # another copy of the app has just created it
