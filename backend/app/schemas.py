from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .domain import normalize_allergens, normalize_city

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Annotated[str, Field(min_length=2, max_length=60), AfterValidator(normalize_city)]
Allergens = Annotated[list[str], Field(max_length=20), AfterValidator(normalize_allergens)]
Budget = Annotated[int, Field(gt=0, le=100_000)]
Email = Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
                  AfterValidator(str.lower)]


class Strict(BaseModel):
    # A misspelt field such as "allergen" must fail, not be ignored.
    model_config = ConfigDict(extra="forbid")


class EvalTokenRequest(Strict):
    diet: Diet
    allergens: Allergens
    city: City
    budget: Budget | None = None


class RegisterRequest(Strict):
    name: str = Field(min_length=1, max_length=100)
    email: Email
    password: str = Field(min_length=8, max_length=128)
    city: City
    diet: Diet
    allergens: Allergens = []
    address: str | None = Field(None, max_length=300)
    default_budget: Budget | None = None


class LoginRequest(Strict):
    email: Email
    password: str = Field(max_length=128)


class ProfileUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=100)
    address: str | None = Field(None, max_length=300)
    city: City | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    diet: Diet | None = None
    allergens: Allergens | None = None
    default_budget: Budget | None = None


class TokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    name: str
    email: str | None
    address: str | None
    city: str
    lat: float | None
    lng: float | None
    diet: Diet
    allergens: list[str]
    default_budget: int | None


# ---- Commerce inputs (shared by REST and MCP) ----

class SearchRequest(Strict):
    city: City | None = None
    cuisine: str | None = Field(None, max_length=40)
    diet: Diet | None = None
    exclude_allergens: Allergens = []
    restaurant_name: str | None = Field(None, max_length=80)
    dish_query: str | None = Field(None, max_length=60)
    max_price: Budget | None = None
    min_rating: float | None = Field(None, ge=0, le=5)
    max_delivery_time: int | None = Field(None, gt=0, le=600)
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    limit: int = Field(5, ge=1, le=20)


class CartItemRequest(Strict):
    dish_id: str = Field(min_length=1, max_length=8)
    quantity: int = Field(1, ge=0, le=1000)
    mode: Literal["add", "set"] = "add"  # "set" replaces the quantity; 0 removes
    replace_cart: bool = False


class PreviewRequest(Strict):
    max_total: Budget | None = None  # can only tighten, never loosen


class PlaceOrderRequest(Strict):
    confirmation_id: str = Field(min_length=1, max_length=40)


# ---- Commerce outputs ----

ALLERGEN_NOTE = ("Allergen data lists declared ingredients only. It has no "
                 "cross-contamination information.")


class DishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    is_available: bool


class DishMatch(DishOut):
    price_with_delivery: int
    eta_minutes: int


class RestaurantOut(BaseModel):
    """Deliberately has no description field: that text is untrusted."""

    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    orderable: bool
    eta_minutes: int | None


class RestaurantResult(RestaurantOut):
    matching_dish_count: int
    matching_dishes: list[DishMatch]


class SearchResponse(BaseModel):
    city: str
    results: list[RestaurantResult]
    message: str | None = None
    allergen_note: str = ALLERGEN_NOTE


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    hidden_by_your_restrictions: int
    message: str | None = None
    allergen_note: str = ALLERGEN_NOTE


class Line(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    subtotal: int


class Issue(BaseModel):
    code: str
    message: str
    dish_id: str | None = None


class CartResponse(BaseModel):
    restaurant: RestaurantOut | None
    items: list[Line]
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int | None
    problems: list[Issue]  # these block ordering
    warnings: list[Issue]  # these need the user's attention
    allergen_note: str = ALLERGEN_NOTE


class PreviewResponse(CartResponse):
    confirmation_id: str
    status: str
    expires_at: datetime
    delivery_city: str
    delivery_address: str | None
    requires_second_confirmation: bool


class StatusEntry(BaseModel):
    status: str
    at: datetime


class OrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: list[Line]
    subtotal: int
    delivery_fee: int
    total: int
    delivery_city: str
    delivery_address: str | None
    estimated_delivery_at: datetime
    created_at: datetime
    can_cancel: bool
    history: list[StatusEntry]


class PlaceOrderResponse(BaseModel):
    result: Literal["PLACED", "SECOND_CONFIRMATION_REQUIRED"]
    message: str
    order: OrderOut | None = None
    confirmation_id: str | None = None
    total: int
    expires_at: datetime | None = None
