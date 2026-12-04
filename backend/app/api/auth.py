from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession
from app.core.security import create_access_token, hash_password, verify_password
from app.db.utils import violated_constraint
from app.models import User
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

USERNAME_TAKEN = "Bu kullanıcı adı zaten kullanımda"


def user_conflict(exc: IntegrityError) -> HTTPException:
    # users_username_key ve idx_users_username_lower (harf duyarsız) ikisi de "username" içerir.
    constraint = violated_constraint(exc) or ""
    if "username" in constraint:
        detail = USERNAME_TAKEN
    elif "email" in constraint:
        detail = "Bu email zaten kullanımda"
    else:
        detail = "Kullanıcı adı veya email zaten kullanımda"
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession) -> User:
    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise user_conflict(exc) from None
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    user = db.scalar(select(User).where(func.lower(User.username) == form.username.lower()))
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kullanıcı adı veya şifre hatalı",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.id))
