"""Location, ETA and opening status."""

import math
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import utcnow
from ..models import Restaurant, UserProfile


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    a1, o1, a2, o2 = map(math.radians, (lat1, lng1, lat2, lng2))
    h = math.sin((a2 - a1) / 2) ** 2 + math.cos(a1) * math.cos(a2) * math.sin((o2 - o1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def user_location(db: Session, profile: UserProfile) -> tuple[float, float] | None:
    """Profile coordinates, else the centre of the city's restaurants (approximate)."""
    if profile.lat is not None and profile.lng is not None:
        return profile.lat, profile.lng
    lat, lng = db.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
        .where(Restaurant.city == profile.city)
    ).one()
    return None if lat is None else (lat, lng)


def eta_minutes(location: tuple[float, float] | None, restaurant: Restaurant,
                prep_minutes: int) -> int | None:
    if location is None:
        return None
    km = haversine_km(*location, restaurant.lat, restaurant.lng)
    return prep_minutes + math.ceil(km / settings.travel_speed_kmph * 60)


def within_hours(open_hours: str, now: datetime | None = None) -> bool:
    local = (now or utcnow()).astimezone(ZoneInfo(settings.timezone)).strftime("%H:%M")
    start, end = open_hours.split("-")
    if start <= end:
        return start <= local < end
    return local >= start or local < end  # crosses midnight, e.g. 18:00-02:00


def orderable(restaurant: Restaurant) -> bool:
    if not restaurant.is_open:
        return False
    return not settings.enforce_open_hours or within_hours(restaurant.open_hours)
