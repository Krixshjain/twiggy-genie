"""Create the tables and load the dataset once, keeping the original ids."""
import json
from pathlib import Path

from sqlalchemy import insert, select, text

from .db import Base, Dish, Restaurant, engine

DATA = Path(__file__).resolve().parent.parent / "data"


def seed() -> None:
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            # If two copies of the app start together, only one seeds at a time.
            conn.execute(text("SELECT pg_advisory_xact_lock(20261227)"))
        Base.metadata.create_all(conn)
        if conn.execute(select(Restaurant.id).limit(1)).first() is None:
            conn.execute(insert(Restaurant), json.loads((DATA / "restaurants.json").read_text("utf-8")))
            conn.execute(insert(Dish), json.loads((DATA / "dishes.json").read_text("utf-8")))
