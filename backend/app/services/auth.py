"""Authentication, shared by the REST API and the MCP server."""

import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import utcnow
from ..models import AuthToken, User, UserProfile
from ..schemas import EvalTokenRequest, RegisterRequest

_hasher = PasswordHasher()
# Verified when the email is unknown, so timing does not reveal which accounts exist.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


class EmailTaken(Exception):
    pass


def _digest(token: str) -> str:
    # Tokens are 256-bit random values, so a fast hash is sufficient.
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user_id: int) -> str:
    token = "tw_" + secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(hours=settings.token_ttl_hours)
    db.add(AuthToken(token_hash=_digest(token), user_id=user_id, expires_at=expires))
    return token


def user_for_token(db: Session, token: str) -> User | None:
    row = db.get(AuthToken, _digest(token))
    if row is None or row.expires_at <= utcnow():
        return None
    return db.get(User, row.user_id)


def revoke_token(db: Session, token: str) -> None:
    if row := db.get(AuthToken, _digest(token)):
        db.delete(row)
        db.commit()


def register(db: Session, data: RegisterRequest) -> str:
    profile = UserProfile(**data.model_dump(exclude={"name", "email", "password"}))
    user = User(name=data.name, email=data.email,
                password_hash=_hasher.hash(data.password), profile=profile)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise EmailTaken
    token = issue_token(db, user.id)
    db.commit()
    return token


def login(db: Session, email: str, password: str) -> str | None:
    user = db.scalar(select(User).where(User.email == email))
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except VerificationError:
        return None
    if user is None:
        return None
    token = issue_token(db, user.id)
    db.commit()
    return token


def create_eval_user(db: Session, data: EvalTokenRequest) -> str:
    profile = UserProfile(city=data.city, diet=data.diet, allergens=data.allergens,
                          default_budget=data.budget)
    user = User(name="Evaluation user", profile=profile)
    db.add(user)
    db.flush()
    token = issue_token(db, user.id)
    db.commit()
    return token
