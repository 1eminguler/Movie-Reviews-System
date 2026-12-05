from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import Paginated
from app.schemas.movie import MovieRead
from app.schemas.review import blank_to_none

ListKind = Literal["watched", "watchlist", "custom"]
ListVisibility = Literal["private", "public"]


def required_name(value: str | None) -> str:
    if blank_to_none(value) is None:
        raise ValueError("Liste adı boş olamaz")
    return value


class ListCreate(BaseModel):
    """kind gönderilse de yok sayılır; yeni liste her zaman custom."""

    name: str = Field(max_length=100)
    description: str | None = Field(default=None, max_length=500)
    visibility: ListVisibility = "private"

    _check_name = field_validator("name")(required_name)
    _normalize_description = field_validator("description")(blank_to_none)


class ListUpdate(BaseModel):
    """PATCH /lists/{id}; yalnızca gönderilen alanlar değişir."""

    name: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    visibility: ListVisibility | None = None

    _normalize_description = field_validator("description")(blank_to_none)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str:
        return required_name(value)

    @model_validator(mode="after")
    def check_fields(self) -> "ListUpdate":
        if not self.model_fields_set:
            raise ValueError("En az bir alan gönderilmeli (name, description veya visibility)")
        if "visibility" in self.model_fields_set and self.visibility is None:
            raise ValueError("visibility boş olamaz")
        return self


class ListSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    kind: ListKind
    visibility: ListVisibility
    item_count: int
    updated_at: datetime
    # En fazla 4 afiş yolu, en son eklenen film önce; afişi olmayan filmler atlanır.
    preview_posters: list[str]


class ListDetail(ListSummary):
    owner_username: str
    items: Paginated[MovieRead]


class ListItemCreate(BaseModel):
    movie_id: int


class ListItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    list_id: int
    movie_id: int
    added_at: datetime


class MyListMembership(BaseModel):
    id: int
    name: str
    kind: ListKind
    visibility: ListVisibility
    contains: bool
