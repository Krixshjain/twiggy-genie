"""Typed inputs and outputs, shared by the REST API and the MCP tools."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class Profile(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = Field(500, ge=0)
    address: str | None = None
    name: str = "Guest"
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="before")
    @classmethod
    def treat_null_as_missing(cls, data):
        return {k: v for k, v in data.items() if v is not None} if isinstance(data, dict) else data


class Signup(Profile):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    address: str = Field(min_length=3, max_length=300)


class Login(BaseModel):
    email: str
    password: str


class ProfileOut(BaseModel):
    user_id: str
    name: str
    email: str | None
    city: str
    address: str
    diet: str
    allergens: list[str]
    budget: int


class DishOut(BaseModel):
    dish_id: str
    name: str
    price: int = Field(description="Price in rupees")
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(description="0 is mild, 5 is very hot")
    allergens: list[str]
    rating: float
    eta_minutes: int = Field(description="Preparation plus travel time")
    allowed: bool = Field(True, description="False if this user must not be served this dish")
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    distance_km: float


class SearchHit(RestaurantOut):
    matching_dish_count: int
    top_dishes: list[DishOut]


class SearchResult(BaseModel):
    restaurants: list[SearchHit]
    hidden_for_diet_or_allergy: int = Field(description="Matching dishes left out because they are unsafe for this user")
    note: str
    suggestions: list[SearchHit] = Field([], description="Other safe dishes to offer when nothing matched")


class Menu(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    spice_level: int
    problem: str | None = Field(None, description="Why this line cannot be ordered, if anything is wrong")


class Cart(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None


class Preview(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    cart: Cart
    delivery_address: str
    warnings: list[str]
    requires_second_confirmation: bool
    next_step: str


class OrderOut(BaseModel):
    order_id: str
    status: Status
    restaurant_name: str
    items: list[CartLine]
    total: int
    delivery_address: str
    eta_minutes: int
    minutes_remaining: int
    can_cancel: bool


class PlaceResult(BaseModel):
    result: Literal["placed", "needs_second_confirmation"]
    order: OrderOut | None = None
    confirmation_id: str | None = Field(None, description="New id to use only after the user agrees a second time")
    message: str
