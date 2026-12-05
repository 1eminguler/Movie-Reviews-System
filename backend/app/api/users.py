from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import user_conflict
from app.api.deps import CurrentUser, DbSession
from app.api.reviews import Paging, paginate_reviews
from app.models import List, Review, User
from app.schemas.common import Paginated
from app.schemas.review import ReviewWithMovie
from app.schemas.user import PublicUser, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

USER_NOT_FOUND = "Kullanıcı bulunamadı"


def get_user_by_username(db: Session, username: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=USER_NOT_FOUND)
    return user


# /me rotaları {username}'den önce tanımlanmalı; yoksa "me" kullanıcı adı sanılır.
@router.get("/me", response_model=UserRead)
def read_me(current_user: CurrentUser) -> User:
    return current_user


@router.patch("/me", response_model=UserRead)
def update_me(payload: UserUpdate, current_user: CurrentUser, db: DbSession) -> User:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(current_user, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise user_conflict(exc) from None
    db.refresh(current_user)
    return current_user


@router.get("/me/reviews", response_model=Paginated[ReviewWithMovie])
def list_my_reviews(current_user: CurrentUser, paging: Paging, db: DbSession) -> dict:
    return paginate_reviews(db, Review.user_id == current_user.id, paging, with_movie=True)


@router.get("/{username}", response_model=PublicUser)
def read_public_profile(username: str, db: DbSession) -> PublicUser:
    user = get_user_by_username(db, username)
    review_count = db.scalar(
        select(func.count()).select_from(Review).where(Review.user_id == user.id)
    )
    # Profil sahibi bakıyor olsa da yalnızca herkese açık listeler sayılır.
    list_count = db.scalar(
        select(func.count())
        .select_from(List)
        .where(List.user_id == user.id, List.visibility == "public")
    )
    return PublicUser(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        bio=user.bio,
        created_at=user.created_at,
        review_count=review_count,
        list_count=list_count,
    )


@router.get("/{username}/reviews", response_model=Paginated[ReviewWithMovie])
def list_user_reviews(username: str, paging: Paging, db: DbSession) -> dict:
    user = get_user_by_username(db, username)
    return paginate_reviews(db, Review.user_id == user.id, paging, with_movie=True)
