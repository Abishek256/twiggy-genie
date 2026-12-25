"""Deterministic reading of the user's words: approvals and hard limits.

Safety does not depend on the model noticing these. Anything read here can only narrow
what is allowed, on top of the account profile that the backend already enforces.
"""

import re

from ..domain import normalize_allergens

_STRONG = {"yes", "yeah", "yep", "confirm", "confirmed", "place", "proceed", "haan", "approve",
           "approved"}
_FILLER = {"please", "pls", "plz", "ok", "okay", "sure", "go", "ahead", "it", "the", "my", "this",
           "order", "now", "do", "i", "kar", "karo", "kardo", "do", "ji", "that", "thanks"}


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("’", "'")).split()


def is_affirmative(message: str) -> bool:
    """True only if the whole message is a yes. "yes but make it two" is not."""
    words = _words(message)
    if not words or "?" in message or len(words) > 8:
        return False
    strong = bool(_STRONG & set(words)) or "go ahead" in " ".join(words)
    return strong and set(words) <= _STRONG | _FILLER


def is_decline(message: str) -> bool:
    words = set(_words(message))
    return bool(words & {"no", "nope", "cancel", "stop", "dont", "nahi"}) and words <= {
        "no", "nope", "cancel", "stop", "dont", "don", "t", "do", "not", "it", "the", "order",
        "place", "please", "thanks", "nahi", "mat", "karo"}


def wants_cancel(message: str) -> bool:
    text = " ".join(_words(message))
    negated = re.search(r"\b(don t|dont|do not|not|never)\b( \w+){0,2} cancel|cancel mat", text)
    return "cancel" in text and not negated


_NUMBER = r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*)\b(?!\s*(?:min|hour|hr|km|star|people|person))"
_BUDGET = re.compile(
    r"(?:under|below|within|less than|upto|up to|max(?:imum)?|budget(?: is| of)?)\s*(?:of\s+)?"
    + _NUMBER, re.I)
_BUDGET_HINGLISH = re.compile(r"(?:₹|rs\.?)?\s*(\d[\d,]*)\s*(?:se kam|ke andar|tak)\b", re.I)
_NO_BUDGET = re.compile(r"\b(no budget|any price|remove (?:the )?budget|budget does ?n.?t matter)\b",
                        re.I)
_ETA = re.compile(r"(?:in|within|under)\s+(\d{1,3})\s*(?:min|mins|minutes)\b", re.I)
_TRIGGER = re.compile(r"\b(allergic to|allergy to|without|avoid|no)\s+((?:[a-z_]+[\s,]*){1,6})", re.I)
_SUFFIX = re.compile(r"\b(tree[ -]?nut|[a-z]+)(?:[ -]free\b|\s+allergy\b)", re.I)
_DIET = re.compile(r"\bi(?: am|'m|m)\s+(?:a\s+)?(?:pure\s+|strict\s+)?(vegetarian|veg|jain)\b", re.I)


_ONE_MORE = re.compile(r"\b(another one|one more|add another)\b", re.I)
_OTHER_COUNT = re.compile(r"\d|\b(two|three|four|five|six|seven|eight|nine|ten)\b", re.I)


def adds_one(message: str) -> bool:
    """"Add another one" means one extra, not a new total of two added on top."""
    return bool(_ONE_MORE.search(message)) and not _OTHER_COUNT.search(message)


def budget(message: str) -> int | None:
    if match := _BUDGET.search(message) or _BUDGET_HINGLISH.search(message):
        return int(match[1].replace(",", "")) or None
    return None


def clears_budget(message: str) -> bool:
    return bool(_NO_BUDGET.search(message))


def eta_limit(message: str) -> int | None:
    match = _ETA.search(message)
    return int(match[1]) if match else None


def diet(message: str) -> str | None:
    if match := _DIET.search(message.replace("’", "'")):
        return "jain" if match[1].lower() == "jain" else "veg"
    return "jain" if re.search(r"\bjain\b", message, re.I) else None


def _allergen(word: str) -> list[str]:
    try:
        return normalize_allergens([word])
    except ValueError:
        return []


def allergens(message: str) -> tuple[set[str], set[str]]:
    """Return (allergens to exclude, stated allergies the menu data cannot check)."""
    found: set[str] = set()
    unknown: set[str] = set()
    text = message.lower().replace("tree nut", "tree_nut")
    for trigger, tail in _TRIGGER.findall(text):
        words = re.findall(r"[a-z_]+", tail)
        for index, word in enumerate(words):
            if word in ("and", "or", "any", "also"):
                continue
            if not (names := _allergen(word)):
                if index == 0 and trigger.startswith("allerg"):
                    unknown.add(word)
                break
            found.update(names)
    for word in _SUFFIX.findall(text):
        found.update(_allergen(word))
    if re.search(r"\beggless\b", text):
        found.add("egg")
    return found, unknown
