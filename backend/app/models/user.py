from datetime import datetime
from urllib.parse import quote

from sqlalchemy import DateTime, FetchedValue, ForeignKey, LargeBinary, String, func, select
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    display_name: Mapped[str | None] = mapped_column(String(50))
    bio: Mapped[str | None] = mapped_column(String(500))
    # users trigger'ı günceller; flush sonrası DB'den okunur.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    @property
    def avatar_url(self) -> str | None:
        # Sürüm (?v=) yeni yüklemede değişir; tarayıcı önbelleği eski fotoğrafı göstermez.
        if self.avatar_updated_at is None:
            return None
        version = int(self.avatar_updated_at.timestamp() * 1000)
        return f"/users/{quote(self.username, safe='')}/avatar?v={version}"


class UserAvatar(Base):
    __tablename__ = "user_avatars"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    content_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# avatar_url için yalnızca zaman damgası; görsel baytları users sorgularına girmez.
User.avatar_updated_at = column_property(
    select(UserAvatar.updated_at).where(UserAvatar.user_id == User.id).scalar_subquery()
)
