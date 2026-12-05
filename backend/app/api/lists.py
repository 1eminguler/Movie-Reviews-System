from fastapi import APIRouter, HTTPException, status
from sqlalchemy import ColumnElement, case, delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, OptionalUser
from app.api.reviews import MOVIE_NOT_FOUND, Paging, not_found
from app.api.users import get_user_by_username
from app.db.utils import violated_constraint
from app.models import List, ListItem, Movie, MovieDetailView, User
from app.schemas.list import (
    ListCreate,
    ListDetail,
    ListItemCreate,
    ListItemRead,
    ListSummary,
    ListUpdate,
    MyListMembership,
)

router = APIRouter(tags=["lists"])

LIST_NOT_FOUND = "Liste bulunamadı"
LIST_NAME_TAKEN = "Bu adla bir listeniz zaten var"
BUILTIN_NOT_DELETABLE = "Hazır listeler silinemez"
BUILTIN_ONLY_VISIBILITY = "Hazır listelerde yalnızca görünürlük değiştirilebilir"
ALREADY_IN_LIST = "Bu film zaten listede"
NOT_IN_LIST = "Film bu listede değil"
PREVIEW_POSTER_LIMIT = 4

item_count = (
    select(func.count())
    .where(ListItem.list_id == List.id)
    .correlate(List)
    .scalar_subquery()
    .label("item_count")
)
# Liste kartları için en fazla 4 afiş, en son eklenenden; afişi olmayan filmler atlanır.
preview_posters = func.array(
    select(Movie.poster_path)
    .join(ListItem, ListItem.movie_id == Movie.id)
    .where(ListItem.list_id == List.id, Movie.poster_path.is_not(None))
    .order_by(ListItem.added_at.desc(), ListItem.movie_id.desc())
    .limit(PREVIEW_POSTER_LIMIT)
    .correlate(List)
    .scalar_subquery()
).label("preview_posters")
# Hazır listeler (watched, watchlist) önce, sonra özel listeler en yeni oluşturulan önce.
list_order = (
    case((List.kind == "watched", 0), (List.kind == "watchlist", 1), else_=2),
    List.created_at.desc(),
    List.id.desc(),
)


def summarize(lst: List, count: int, posters: list[str]) -> dict:
    return {
        "id": lst.id,
        "name": lst.name,
        "description": lst.description,
        "kind": lst.kind,
        "visibility": lst.visibility,
        "item_count": count,
        "updated_at": lst.updated_at,
        "preview_posters": posters,
    }


def get_own_list(db: Session, list_id: int, user: User) -> List:
    # Başkasının listesi de "bulunamadı": varlığı sızmasın.
    lst = db.scalar(select(List).where(List.id == list_id, List.user_id == user.id))
    if lst is None:
        raise not_found(LIST_NOT_FOUND)
    return lst


def list_stats(db: Session, list_id: int) -> tuple[int, list[str]]:
    count, posters = db.execute(select(item_count, preview_posters).where(List.id == list_id)).one()
    return count, posters


def commit_list(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == "lists_user_id_name_key":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=LIST_NAME_TAKEN) from None
        raise


@router.get("/users/{username}/lists", response_model=list[ListSummary])
def list_user_lists(username: str, viewer: OptionalUser, db: DbSession) -> list[dict]:
    owner = get_user_by_username(db, username)
    conditions: list[ColumnElement[bool]] = [List.user_id == owner.id]
    if viewer is None or viewer.id != owner.id:
        conditions.append(List.visibility == "public")
    rows = db.execute(
        select(List, item_count, preview_posters).where(*conditions).order_by(*list_order)
    ).all()
    return [summarize(lst, count, posters) for lst, count, posters in rows]


@router.post("/lists", response_model=ListSummary, status_code=status.HTTP_201_CREATED)
def create_list(payload: ListCreate, current_user: CurrentUser, db: DbSession) -> dict:
    lst = List(
        user_id=current_user.id,
        name=payload.name,
        description=payload.description,
        visibility=payload.visibility,
        kind="custom",
    )
    db.add(lst)
    commit_list(db)
    db.refresh(lst)
    return summarize(lst, 0, [])


@router.get("/lists/{list_id}", response_model=ListDetail)
def get_list(list_id: int, paging: Paging, viewer: OptionalUser, db: DbSession) -> dict:
    row = db.execute(
        select(List, item_count, preview_posters, User.username)
        .join(User)
        .where(List.id == list_id)
    ).one_or_none()
    if row is None:
        raise not_found(LIST_NOT_FOUND)
    lst, count, posters, owner_username = row
    if lst.visibility != "public" and (viewer is None or viewer.id != lst.user_id):
        raise not_found(LIST_NOT_FOUND)
    movies = db.scalars(
        select(MovieDetailView)
        .join(ListItem, ListItem.movie_id == MovieDetailView.id)
        .where(ListItem.list_id == lst.id)
        .order_by(ListItem.added_at.desc(), ListItem.movie_id.desc())
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return {
        **summarize(lst, count, posters),
        "owner_username": owner_username,
        "items": {
            "items": movies,
            "total": count,
            "page": paging.page,
            "page_size": paging.page_size,
        },
    }


@router.patch("/lists/{list_id}", response_model=ListSummary)
def update_list(
    list_id: int, payload: ListUpdate, current_user: CurrentUser, db: DbSession
) -> dict:
    lst = get_own_list(db, list_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    if lst.kind != "custom" and set(changes) - {"visibility"}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=BUILTIN_ONLY_VISIBILITY)
    for field, value in changes.items():
        setattr(lst, field, value)
    commit_list(db)
    db.refresh(lst)
    return summarize(lst, *list_stats(db, lst.id))


@router.delete("/lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(list_id: int, current_user: CurrentUser, db: DbSession) -> None:
    lst = get_own_list(db, list_id, current_user)
    if lst.kind != "custom":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=BUILTIN_NOT_DELETABLE)
    db.delete(lst)
    db.commit()


@router.post(
    "/lists/{list_id}/items", response_model=ListItemRead, status_code=status.HTTP_201_CREATED
)
def add_list_item(
    list_id: int, payload: ListItemCreate, current_user: CurrentUser, db: DbSession
) -> ListItem:
    lst = get_own_list(db, list_id, current_user)
    item = ListItem(list_id=lst.id, movie_id=payload.movie_id)
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = violated_constraint(exc)
        if constraint == "list_items_pkey":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=ALREADY_IN_LIST) from None
        if constraint == "list_items_movie_id_fkey":
            raise not_found(MOVIE_NOT_FOUND) from None
        raise
    db.refresh(item)
    return item


@router.delete("/lists/{list_id}/items/{movie_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_list_item(list_id: int, movie_id: int, current_user: CurrentUser, db: DbSession) -> None:
    lst = get_own_list(db, list_id, current_user)
    result = db.execute(
        delete(ListItem).where(ListItem.list_id == lst.id, ListItem.movie_id == movie_id)
    )
    if result.rowcount == 0:
        db.rollback()
        raise not_found(NOT_IN_LIST)
    db.commit()


@router.get("/movies/{movie_id}/my-lists", response_model=list[MyListMembership])
def my_lists_for_movie(movie_id: int, current_user: CurrentUser, db: DbSession) -> list[dict]:
    if db.get(Movie, movie_id) is None:
        raise not_found(MOVIE_NOT_FOUND)
    contains = exists().where(ListItem.list_id == List.id, ListItem.movie_id == movie_id)
    rows = db.execute(
        select(List.id, List.name, List.kind, List.visibility, contains.label("contains"))
        .where(List.user_id == current_user.id)
        .order_by(*list_order)
    ).all()
    return [row._asdict() for row in rows]
