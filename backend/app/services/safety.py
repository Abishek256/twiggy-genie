"""The only place that decides whether a dish may be served to a user."""

from ..domain import diet_allows
from ..models import Dish, UserProfile


def dish_violations(dish: Dish, profile: UserProfile) -> list[tuple[str, str]]:
    found = []
    if not diet_allows(profile.diet, dish.veg_type, dish.jain_friendly):
        found.append(("DIET_VIOLATION", f"{dish.name} is not allowed on a {profile.diet} diet."))
    if hits := sorted(set(profile.allergens) & set(dish.allergens)):
        found.append(("ALLERGEN_VIOLATION", f"{dish.name} contains {', '.join(hits)}."))
    if not dish.is_available:
        found.append(("DISH_UNAVAILABLE", f"{dish.name} is currently unavailable."))
    return found
