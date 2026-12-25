from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..schemas import ProfileResponse, ProfileUpdate

router = APIRouter(prefix="/api/profile")
_NOT_NULL = {"name", "city", "diet", "allergens"}


def _view(user: User) -> dict:
    p = user.profile
    fields = ("address", "city", "lat", "lng", "diet", "allergens", "default_budget")
    return {"name": user.name, "email": user.email, **{f: getattr(p, f) for f in fields}}


@router.get("", response_model=ProfileResponse)
def get_profile(user: User = Depends(current_user)):
    return _view(user)


@router.patch("", response_model=ProfileResponse)
def update_profile(data: ProfileUpdate, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    changes = data.model_dump(exclude_unset=True)
    if bad := [k for k, v in changes.items() if k in _NOT_NULL and v is None]:
        raise HTTPException(422, f"Fields cannot be null: {bad}")
    # Old coordinates must not follow the user to a new city.
    if "city" in changes and changes["city"] != user.profile.city:
        changes.setdefault("lat", None)
        changes.setdefault("lng", None)
    for key, value in changes.items():
        setattr(user if key == "name" else user.profile, key, value)
    db.commit()
    return _view(user)
