import re
from itertools import count

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models import User, UserAvatar

pytestmark = pytest.mark.integration

_ids = count(1)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 64
MAX_BYTES = 2 * 1024 * 1024
AVATAR_URL = re.compile(r"^/users/(?P<name>[^/?]+)/avatar\?v=(?P<v>\d+)$")


@pytest.fixture
def make_user(db):
    def factory(name=None):
        name = name or f"avatar_user_{next(_ids)}"
        user = User(username=name, email=f"{name}@example.com", password_hash="x")
        db.add(user)
        db.flush()
        user.headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
        return user

    return factory


def upload(client, user, data, filename="avatar.webp", content_type="image/webp"):
    return client.put(
        "/users/me/avatar",
        files={"file": (filename, data, content_type)},
        headers=user.headers,
    )


# --- PUT /users/me/avatar ----------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected_type"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp")],
)
def test_upload_returns_user_with_versioned_avatar_url(client, make_user, data, expected_type):
    user = make_user("Alice")

    response = upload(client, user, data)

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "Alice"
    assert "email" in body  # UserRead
    match = AVATAR_URL.match(body["avatar_url"])
    assert match and match["name"] == "Alice"

    image = client.get(body["avatar_url"])
    assert image.status_code == 200
    assert image.content == data
    assert image.headers["content-type"] == expected_type


def test_content_type_comes_from_bytes_not_from_client(client, make_user):
    user = make_user()

    assert (
        upload(client, user, PNG, filename="x.webp", content_type="image/webp").status_code == 200
    )

    image = client.get(f"/users/{user.username}/avatar")
    assert image.headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    "data",
    [b"not an image at all", b"GIF89a" + b"\x00" * 32, b"<svg xmlns='x'></svg>", b""],
)
def test_upload_rejects_non_jpeg_png_webp(client, make_user, data):
    user = make_user()

    response = upload(client, user, data, content_type="image/png")

    assert response.status_code == 422
    assert response.json() == {"detail": "Yalnızca JPEG, PNG veya WebP yüklenebilir"}


def test_upload_rejects_files_over_2_mb(client, make_user):
    user = make_user()

    response = upload(client, user, PNG + b"\x00" * MAX_BYTES)

    assert response.status_code == 413
    assert response.json() == {"detail": "Profil fotoğrafı en fazla 2 MB olabilir"}


def test_upload_exactly_2_mb_is_accepted(client, make_user):
    user = make_user()

    data = PNG + b"\x00" * (MAX_BYTES - len(PNG))
    assert upload(client, user, data).status_code == 200


def test_upload_without_file_is_422(client, make_user):
    user = make_user()

    response = client.put("/users/me/avatar", headers=user.headers)

    assert response.status_code == 422


def test_upload_requires_token(client):
    response = client.put("/users/me/avatar", files={"file": ("a.png", PNG, "image/png")})

    assert response.status_code == 401


def test_second_upload_replaces_image(client, db, make_user):
    user = make_user()
    upload(client, user, PNG)

    response = upload(client, user, JPEG)

    assert response.status_code == 200
    assert client.get(f"/users/{user.username}/avatar").content == JPEG
    rows = db.scalars(select(UserAvatar).where(UserAvatar.user_id == user.id)).all()
    assert len(rows) == 1


def test_avatar_url_version_changes_on_reupload(client, make_user):
    user = make_user()
    first = upload(client, user, PNG).json()["avatar_url"]

    second = upload(client, user, JPEG).json()["avatar_url"]

    assert first != second


# --- avatar_url alanları --------------------------------------------------------------


def test_avatar_url_is_null_without_avatar(client, make_user):
    user = make_user()

    assert client.get("/users/me", headers=user.headers).json()["avatar_url"] is None
    assert client.get(f"/users/{user.username}").json()["avatar_url"] is None


def test_me_and_public_profile_return_avatar_url(client, make_user):
    user = make_user()
    url = upload(client, user, PNG).json()["avatar_url"]

    assert client.get("/users/me", headers=user.headers).json()["avatar_url"] == url
    assert client.get(f"/users/{user.username}").json()["avatar_url"] == url


def test_avatar_url_follows_username_change(client, make_user):
    user = make_user()
    upload(client, user, PNG)

    body = client.patch("/users/me", json={"username": "renamed_avatar"}, headers=user.headers)

    assert AVATAR_URL.match(body.json()["avatar_url"])["name"] == "renamed_avatar"
    assert client.get("/users/renamed_avatar/avatar").content == PNG


# --- GET /users/{username}/avatar ---------------------------------------------------


def test_get_avatar_headers(client, make_user):
    user = make_user()
    upload(client, user, WEBP)

    image = client.get(f"/users/{user.username}/avatar")

    assert image.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in image.headers["cache-control"]


def test_get_avatar_username_is_case_insensitive(client, make_user):
    user = make_user("CaseUser")
    upload(client, user, PNG)

    assert client.get("/users/caseuser/avatar").content == PNG


def test_get_avatar_without_avatar_is_404(client, make_user):
    user = make_user()

    response = client.get(f"/users/{user.username}/avatar")

    assert response.status_code == 404
    assert response.json() == {"detail": "Profil fotoğrafı bulunamadı"}


def test_get_avatar_for_missing_user_is_404(client):
    response = client.get("/users/nobody_here_xyz/avatar")

    assert response.status_code == 404
    assert response.json() == {"detail": "Kullanıcı bulunamadı"}


# --- DELETE /users/me/avatar --------------------------------------------------------


def test_delete_avatar(client, make_user):
    user = make_user()
    upload(client, user, PNG)

    assert client.delete("/users/me/avatar", headers=user.headers).status_code == 204
    assert client.get(f"/users/{user.username}/avatar").status_code == 404
    assert client.get("/users/me", headers=user.headers).json()["avatar_url"] is None


def test_delete_without_avatar_is_204(client, make_user):
    user = make_user()

    assert client.delete("/users/me/avatar", headers=user.headers).status_code == 204


def test_delete_requires_token(client):
    assert client.delete("/users/me/avatar").status_code == 401


def test_delete_only_touches_own_avatar(client, make_user):
    alice = make_user()
    bob = make_user()
    upload(client, alice, PNG)
    upload(client, bob, JPEG)

    client.delete("/users/me/avatar", headers=bob.headers)

    assert client.get(f"/users/{alice.username}/avatar").content == PNG


# --- veritabanı kuralları -------------------------------------------------------------


def test_deleting_user_deletes_avatar(client, db, make_user):
    user = make_user()
    upload(client, user, PNG)
    user_id = user.id

    db.delete(user)
    db.flush()

    assert db.get(UserAvatar, user_id) is None
