"""Load data/original/*.json into the database. Safe to re-run.

Run from backend/:  python -m scripts.import_dataset
With --if-empty it does nothing when dishes are already loaded (used at server start).
"""

import json
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.domain import ALLERGENS
from app.models import Dish, DishAllergen, Restaurant

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "original"


class RestaurantRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^R\d{3}$")
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float = Field(ge=0, le=5)
    open_hours: str = Field(pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)  # README says 1-5, data also uses 0
    allergens: list[Literal[ALLERGENS]]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


def _load(name: str, schema: type[BaseModel], data_dir: Path) -> list:
    # Any invalid row aborts the import: nothing is silently dropped.
    rows = [schema.model_validate(r) for r in json.loads((data_dir / name).read_text("utf-8"))]
    if len({r.id for r in rows}) != len(rows):
        raise ValueError(f"Duplicate ids in {name}")
    return rows


def import_dataset(db: Session, data_dir: Path = DATA_DIR) -> tuple[int, int]:
    restaurants = _load("restaurants.json", RestaurantRow, data_dir)
    dishes = _load("dishes.json", DishRow, data_dir)
    known = {r.id for r in restaurants}
    if orphans := [d.id for d in dishes if d.restaurant_id not in known]:
        raise ValueError(f"Dishes with unknown restaurant: {orphans[:5]}")
    for r in restaurants:
        db.merge(Restaurant(**r.model_dump()))
    db.flush()
    for d in dishes:
        rows = [DishAllergen(dish_id=d.id, allergen=a) for a in set(d.allergens)]
        db.merge(Dish(**d.model_dump(exclude={"allergens"}), allergen_rows=rows))
    db.commit()
    return len(restaurants), len(dishes)


if __name__ == "__main__":
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        if "--if-empty" in sys.argv and session.scalar(select(Dish.id).limit(1)):
            print("Dataset already loaded")
        else:
            print("Imported %d restaurants, %d dishes" % import_dataset(session))
