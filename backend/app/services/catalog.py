"""Restaurant search and menus. All filtering is deterministic."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..domain import diet_allows
from ..errors import DomainError
from ..models import Dish, Restaurant, User
from ..schemas import SearchRequest
from .delivery import eta_minutes, orderable, user_location
from .safety import dish_violations

_DISH_FIELDS = ("id", "name", "veg_type", "jain_friendly", "spice_level", "allergens",
                "price", "prep_minutes", "rating", "is_available")


def dish_view(dish: Dish) -> dict:
    return {f: getattr(dish, f) for f in _DISH_FIELDS}


def restaurant_view(r: Restaurant, eta: int | None) -> dict:
    fields = ("id", "name", "city", "cuisine", "rating", "price_band", "open_hours", "is_open")
    return {**{f: getattr(r, f) for f in fields}, "orderable": orderable(r), "eta_minutes": eta}


def _matches(dish: Dish, q: SearchRequest) -> bool:
    """Request filters. They narrow the profile rules and never replace them."""
    name = dish.name.lower()
    return (
        (q.diet is None or diet_allows(q.diet, dish.veg_type, dish.jain_friendly))
        and not set(q.exclude_allergens) & set(dish.allergens)
        and (q.max_price is None or dish.price <= q.max_price)
        and (q.min_spice is None or dish.spice_level >= q.min_spice)
        and (q.max_spice is None or dish.spice_level <= q.max_spice)
        and all(word in name for word in (q.dish_query or "").lower().split())
    )


def _why_nothing(profile, q: SearchRequest, dishes: list[Dish], closed: list[str],
                 any_open: bool) -> str:
    """Say why a search is empty, so that "not safe for you" is never reported as "closed"."""
    words = (q.dish_query or "").lower().split()
    named = [d for d in dishes if all(w in d.name.lower() for w in words)]
    if named and (words or q.cuisine or q.restaurant_name):
        avoid = set(profile.allergens) | set(q.exclude_allergens)
        diets = [profile.diet] + ([q.diet] if q.diet else [])
        hits: set[str] = set()
        unsuitable = 0
        for dish in named:
            found = avoid & set(dish.allergens)
            wrong_diet = not all(diet_allows(d, dish.veg_type, dish.jain_friendly) for d in diets)
            hits |= found
            unsuitable += bool(found or wrong_diet)
        if unsuitable == len(named):
            why = [f"contain {', '.join(sorted(hits))}"] if hits else []
            if not all(diet_allows(d, x.veg_type, x.jain_friendly) for d in diets for x in named):
                why.append("do not suit the diet")
            return ("Open restaurants do serve matching dishes, but this user cannot have any "
                    f"of them: they {' or '.join(why)}. This is not because of closures.")
        return ("Matching dishes are on open menus, but none meets all of the price, spice, "
                "delivery time and safety requirements together.")
    message = ("No open restaurant has a dish by that name." if words and any_open else
               "No open restaurant has a dish that meets all of these requirements.")
    if closed and (q.restaurant_name or not any_open):
        message += f" Currently closed: {', '.join(sorted(closed)[:5])}."
    return message


def search_restaurants(db: Session, user: User, q: SearchRequest) -> dict:
    profile = user.profile
    city = profile.city
    empty = {"city": city, "results": []}
    if q.city and q.city != city:
        return {**empty, "message": f"Delivery is to {city}. Change your profile city to "
                                    f"order in {q.city}."}
    location = user_location(db, profile)
    stmt = select(Restaurant).where(Restaurant.city == city)
    if q.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= q.min_rating)
    restaurants = db.scalars(stmt).all()
    if not restaurants and location is None:
        return {**empty, "message": f"Twiggy has no restaurants in {city}."}
    if q.cuisine:
        wanted = q.cuisine.strip().lower()
        restaurants = [r for r in restaurants if r.cuisine.lower().startswith(wanted)]
    if q.restaurant_name:
        # Whole words, so that "7" does not match "Cafe 77".
        words = q.restaurant_name.lower().split()
        restaurants = [r for r in restaurants if set(words) <= set(r.name.lower().split())]
        if not restaurants:
            return {**empty, "message": f"No restaurant called '{q.restaurant_name}' matches "
                                        f"in {city}. Do not assume which one was meant."}

    open_now = {r.id: r for r in restaurants if orderable(r)}
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id.in_(open_now))).all()
    by_restaurant: dict[str, list[dict]] = {}
    for dish in dishes:
        if dish_violations(dish, profile) or not _matches(dish, q):
            continue
        eta = eta_minutes(location, open_now[dish.restaurant_id], dish.prep_minutes)
        if q.max_delivery_time is not None and eta > q.max_delivery_time:
            continue
        by_restaurant.setdefault(dish.restaurant_id, []).append(
            {**dish_view(dish), "eta_minutes": eta,
             "price_with_delivery": dish.price + settings.delivery_fee})

    results = []
    for rid, found in by_restaurant.items():
        found.sort(key=lambda d: (-d["rating"], d["price"], d["id"]))
        # Menus repeat names at different prices: show the best rated of each name.
        unique = list({d["name"]: d for d in reversed(found)}.values())[::-1]
        results.append({**restaurant_view(open_now[rid], min(d["eta_minutes"] for d in found)),
                        "matching_dish_count": len(found), "matching_dishes": unique[:5]})
    results.sort(key=lambda r: (-r["rating"], r["eta_minutes"], r["id"]))

    message = None
    if not results:
        closed = [r.name for r in restaurants if not orderable(r)]
        message = _why_nothing(profile, q, dishes, closed, bool(open_now))
    return {"city": city, "results": results[: q.limit], "message": message}


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    restaurant = db.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise DomainError("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id}.", 404)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id)
                        .order_by(Dish.id)).all()
    safe = [d for d in dishes if not dish_violations(d, user.profile)]
    notes = []
    if not orderable(restaurant):
        notes.append(f"{restaurant.name} is closed and cannot take orders now.")
    served_here = restaurant.city == user.profile.city
    if not served_here:
        notes.append(f"{restaurant.name} is in {restaurant.city} and cannot deliver to "
                     f"{user.profile.city}.")
    eta = None
    if served_here and safe:
        eta = eta_minutes(user_location(db, user.profile), restaurant,
                          min(d.prep_minutes for d in safe))
    return {"restaurant": restaurant_view(restaurant, eta),
            "dishes": [dish_view(d) for d in safe],
            "hidden_by_your_restrictions": len(dishes) - len(safe),
            "message": " ".join(notes) or None}
