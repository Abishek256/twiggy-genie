from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import bearer_token, current_user
from ..schemas import EvalTokenRequest, LoginRequest, RegisterRequest, TokenResponse
from ..services import auth

router = APIRouter(prefix="/api")


@router.post("/auth/register", response_model=TokenResponse, status_code=201)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    try:
        return {"token": auth.register(db, data)}
    except auth.EmailTaken:
        raise HTTPException(409, "Email already registered")


@router.post("/auth/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    token = auth.login(db, data.email, data.password)
    if token is None:
        raise HTTPException(401, "Invalid email or password")
    return {"token": token}


@router.post("/auth/logout", status_code=204, dependencies=[Depends(current_user)])
def logout(token: str = Depends(bearer_token), db: Session = Depends(get_db)):
    auth.revoke_token(db, token)
    return Response(status_code=204)


@router.post("/eval/token", response_model=TokenResponse)
def eval_token(data: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh user with the given profile and return its bearer token."""
    return {"token": auth.create_eval_user(db, data)}
