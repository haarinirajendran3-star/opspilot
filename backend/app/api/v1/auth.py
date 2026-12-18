from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, oauth2_scheme
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.models.revoked_token import RevokedToken
from app.core.security import decode_access_token
from app.schemas.auth import LoginRequest, TokenResponse, UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession, request: Request) -> User:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=email, full_name=payload.full_name.strip(), hashed_password=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    request.state.actor_id = user.id
    return user


def _authenticate(email: str, password: str, db) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None or not verify_password(password, user.hashed_password) or not user.is_active:
        raise HTTPException(status_code=401, detail="Incorrect email or password", headers={"WWW-Authenticate": "Bearer"})
    return user


def _token_for(user: User) -> TokenResponse:
    token = create_access_token(str(user.id), timedelta(minutes=settings.access_token_expire_minutes))
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: DbSession, request: Request) -> TokenResponse:
    user = _authenticate(payload.email, payload.password, db)
    request.state.actor_id = user.id
    return _token_for(user)


@router.post("/token", response_model=TokenResponse, include_in_schema=False)
def oauth_login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession, request: Request) -> TokenResponse:
    user = _authenticate(form.username, form.password, db)
    request.state.actor_id = user.id
    return _token_for(user)


@router.post("/refresh", response_model=TokenResponse)
def refresh(current_user: CurrentUser) -> TokenResponse:
    return _token_for(current_user)


@router.post("/logout")
def logout(token: Annotated[str, Depends(oauth2_scheme)], current_user: CurrentUser, db: DbSession) -> dict[str, str]:
    payload = decode_access_token(token)
    jti = payload.get("jti")
    if jti and db.get(RevokedToken, jti) is None:
        db.add(RevokedToken(jti=jti, expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc)))
        db.commit()
    return {"message": "Logged out. The access token has been revoked."}


@router.get("/me", response_model=UserRead)
def me(current_user: CurrentUser) -> User:
    return current_user
