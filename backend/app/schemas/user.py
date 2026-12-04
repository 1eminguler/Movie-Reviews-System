from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.review import blank_to_none

BCRYPT_MAX_BYTES = 72
# /users/me rotalarıyla çakışır; kullanıcı adı aramaları harf duyarsız.
RESERVED_USERNAMES = {"me"}


def not_reserved(value: str) -> str:
    if value.lower() in RESERVED_USERNAMES:
        raise ValueError("Bu kullanıcı adı kullanılamaz")
    return value


Username = Annotated[str, Field(min_length=3, max_length=50), AfterValidator(not_reserved)]


class UserCreate(BaseModel):
    username: Username
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
            raise ValueError(f"Şifre UTF-8'de en fazla {BCRYPT_MAX_BYTES} bayt olabilir")
        return value


class UserUpdate(BaseModel):
    """PATCH /users/me; yalnızca gönderilen alanlar değişir."""

    username: Username | None = None
    display_name: str | None = Field(default=None, max_length=50)
    bio: str | None = Field(default=None, max_length=500)

    _normalize_text = field_validator("display_name", "bio")(blank_to_none)

    @model_validator(mode="after")
    def check_fields(self) -> "UserUpdate":
        if not self.model_fields_set:
            raise ValueError("En az bir alan gönderilmeli (username, display_name veya bio)")
        if "username" in self.model_fields_set and self.username is None:
            raise ValueError("username boş olamaz")
        return self


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    display_name: str | None
    bio: str | None
    avatar_url: str | None = None
    created_at: datetime


class PublicUser(BaseModel):
    """Herkese açık profil; email içermez."""

    id: int
    username: str
    display_name: str | None = None
    bio: str | None = None
    avatar_url: str | None = None
    created_at: datetime
    review_count: int
    list_count: int = 0
