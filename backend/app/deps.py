from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .services import auth

bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Missing, invalid or expired bearer token",
                         headers={"WWW-Authenticate": "Bearer"})


def bearer_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if creds is None:
        raise _unauthorized()
    return creds.credentials


def current_user(token: str = Depends(bearer_token), db: Session = Depends(get_db)) -> User:
    user = auth.user_for_token(db, token)
    if user is None:
        raise _unauthorized()
    return user
