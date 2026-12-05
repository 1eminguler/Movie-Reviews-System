from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import user_conflict
from app.api.deps import CurrentUser, DbSession
from app.api.reviews import Paging, paginate_reviews
from app.models import List, Review, User, UserAvatar
from app.schemas.common import Paginated
from app.schemas.review import ReviewWithMovie
from app.schemas.user import PublicUser, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

USER_NOT_FOUND = "Kullanıcı bulunamadı"
AVATAR_NOT_FOUND = "Profil fotoğrafı bulunamadı"
AVATAR_TOO_LARGE = "Profil fotoğrafı en fazla 2 MB olabilir"
AVATAR_BAD_TYPE = "Yalnızca JPEG, PNG veya WebP yüklenebilir"
AVATAR_MAX_BYTES = 2 * 1024 * 1024


def sniff_image_type(data: bytes) -> str | None:
    """Türü istemcinin söylediğinden değil, dosya imzasından belirler."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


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


@router.put("/me/avatar", response_model=UserRead)
def upload_avatar(
    current_user: CurrentUser, db: DbSession, file: Annotated[UploadFile, File()]
) -> User:
    # Frontend 256x256 WebP/JPEG gönderir; sunucu yalnızca tür ve boyutu doğrular.
    data = file.file.read(AVATAR_MAX_BYTES + 1)
    if len(data) > AVATAR_MAX_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=AVATAR_TOO_LARGE)
    content_type = sniff_image_type(data)
    if content_type is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=AVATAR_BAD_TYPE)
    # clock_timestamp: aynı işlemdeki iki yükleme de farklı sürüm (?v=) alsın.
    values = {"content_type": content_type, "data": data, "updated_at": func.clock_timestamp()}
    db.execute(
        insert(UserAvatar)
        .values(user_id=current_user.id, **values)
        .on_conflict_do_update(index_elements=[UserAvatar.user_id], set_=values)
    )
    db.commit()
    db.refresh(current_user)
    return current_user


@router.delete("/me/avatar", status_code=status.HTTP_204_NO_CONTENT)
def delete_avatar(current_user: CurrentUser, db: DbSession) -> None:
    db.execute(delete(UserAvatar).where(UserAvatar.user_id == current_user.id))
    db.commit()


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
        avatar_url=user.avatar_url,
        created_at=user.created_at,
        review_count=review_count,
        list_count=list_count,
    )


@router.get("/{username}/reviews", response_model=Paginated[ReviewWithMovie])
def list_user_reviews(username: str, paging: Paging, db: DbSession) -> dict:
    user = get_user_by_username(db, username)
    return paginate_reviews(db, Review.user_id == user.id, paging, with_movie=True)


@router.get("/{username}/avatar", response_class=Response)
def read_avatar(username: str, db: DbSession) -> Response:
    user = get_user_by_username(db, username)
    avatar = db.get(UserAvatar, user.id)
    if avatar is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=AVATAR_NOT_FOUND)
    return Response(
        content=avatar.data,
        media_type=avatar.content_type,
        headers={
            # avatar_url sürümlü (?v=) olduğu için uzun önbellek güvenli.
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )
