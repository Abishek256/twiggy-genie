"""Safety vocabulary. Every input path normalises through these functions."""

import re

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
CITIES = ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune")

_ALLERGEN_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "milk": "dairy", "lactose": "dairy",
    "eggs": "egg",
    "wheat": "gluten",
    "soya": "soy", "soybean": "soy", "soybeans": "soy",
    "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish", "crab": "shellfish",
    "tree_nuts": "tree_nut", "treenut": "tree_nut", "treenuts": "tree_nut",
}
# "nuts" is ambiguous, so it blocks both kinds.
_GROUPS = {"nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut")}
_CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "madras": "Chennai",
                 "new delhi": "Delhi", "poona": "Pune"}


def normalize_allergens(values: list[str]) -> list[str]:
    result: set[str] = set()
    unknown: list[str] = []
    for raw in values:
        key = re.sub(r"[\s\-]+", "_", raw.strip().lower())
        if key in _GROUPS:
            result.update(_GROUPS[key])
        elif (name := _ALLERGEN_ALIASES.get(key, key)) in ALLERGENS:
            result.add(name)
        else:
            unknown.append(raw)
    if unknown:
        # Fail closed: an allergen we cannot check must never be silently dropped.
        raise ValueError(
            f"Unsupported allergen(s) {unknown}. Menu data only declares: {', '.join(ALLERGENS)}."
        )
    return sorted(result)


def normalize_city(value: str) -> str:
    """Canonical spelling for served cities; other cities are kept (they match nothing)."""
    text = " ".join(value.split())
    lower = text.lower()
    return next((c for c in CITIES if c.lower() == lower), _CITY_ALIASES.get(lower, text))


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Unknown diets or food types are rejected."""
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly is True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    return False
