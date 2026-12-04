from datetime import date, datetime, timedelta, timezone
from itertools import count

import pytest
from sqlalchemy import event, update

from app.core.security import create_access_token
from app.models import Movie, Review, User

pytestmark = pytest.mark.integration

_ids = count(1)


@pytest.fixture
def make_movie(db):
    def factory(title="Profile Movie", poster_path=None, release_date=None):
        movie = Movie(
            tmdb_id=970_000 + next(_ids),
            title=title,
            poster_path=poster_path,
            release_date=release_date,
        )
        db.add(movie)
        db.flush()
        return movie

    return factory


@pytest.fixture
def make_user(db):
    def factory(name=None):
        name = name or f"profile_user_{next(_ids)}"
        user = User(username=name, email=f"{name}@example.com", password_hash="x")
        db.add(user)
        db.flush()
        user.headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
        return user

    return factory


@pytest.fixture
def alice(make_user):
    return make_user("alice")


@pytest.fixture
def bob(make_user):
    return make_user("bob")


def add_review(db, user, movie, rating=4, created_at=None):
    review = Review(movie_id=movie.id, user_id=user.id, rating=rating)
    db.add(review)
    db.flush()
    if created_at is not None:
        db.execute(update(Review).where(Review.id == review.id).values(created_at=created_at))
    return review


@pytest.fixture
def statements(test_engine):
    executed = []

    def record(conn, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    event.listen(test_engine, "before_cursor_execute", record)
    yield executed
    event.remove(test_engine, "before_cursor_execute", record)


# --- GET /users/{username} --------------------------------------------------------


def test_public_profile_fields_without_email(client, alice):
    response = client.get("/users/alice")

    assert response.status_code == 200
    body = response.json()
    assert "email" not in body
    assert body["id"] == alice.id
    assert body["username"] == "alice"
    assert body["display_name"] is None
    assert body["bio"] is None
    assert body["avatar_url"] is None
    assert body["review_count"] == 0
    assert body["list_count"] == 0
    assert body["created_at"]


def test_public_profile_username_is_case_insensitive(client, alice):
    response = client.get("/users/ALICE")

    assert response.status_code == 200
    assert response.json()["id"] == alice.id


def test_public_profile_missing_user_is_404(client):
    response = client.get("/users/no_such_user_xyz")

    assert response.status_code == 404
    assert response.json() == {"detail": "Kullanıcı bulunamadı"}


def test_public_profile_review_count(client, db, make_movie, alice, bob):
    add_review(db, alice, make_movie("A"))
    add_review(db, alice, make_movie("B"))
    add_review(db, bob, make_movie("C"))

    assert client.get("/users/alice").json()["review_count"] == 2


# --- GET /users/{username}/reviews -------------------------------------------------


def test_user_reviews_only_that_user_newest_first_with_movie(client, db, make_movie, alice, bob):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    old_movie = make_movie("Old", poster_path="/old.jpg", release_date=date(1999, 3, 31))
    new_movie = make_movie("New")
    old = add_review(db, alice, old_movie, created_at=base)
    new = add_review(db, alice, new_movie, created_at=base + timedelta(days=1))
    add_review(db, bob, old_movie)

    body = client.get("/users/alice/reviews").json()

    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [new.id, old.id]
    assert {item["username"] for item in body["items"]} == {"alice"}
    newest, oldest = body["items"]
    assert newest["movie_title"] == "New"
    assert newest["movie_poster_path"] is None
    assert newest["movie_release_date"] is None
    assert oldest["movie_title"] == "Old"
    assert oldest["movie_poster_path"] == "/old.jpg"
    assert oldest["movie_release_date"] == "1999-03-31"


def test_user_reviews_pagination(client, db, make_movie, alice):
    for i in range(3):
        add_review(db, alice, make_movie(f"M{i}"))

    body = client.get("/users/alice/reviews?page=2&page_size=1").json()

    assert len(body["items"]) == 1
    assert body["total"] == 3
    assert body["page"] == 2
    assert body["page_size"] == 1


def test_user_reviews_query_count_does_not_grow_with_reviews(
    client, db, make_movie, alice, statements
):
    def selects_for_listing():
        db.expire_all()
        statements.clear()
        client.get("/users/alice/reviews")
        return [s for s in statements if s.lstrip().upper().startswith("SELECT")]

    add_review(db, alice, make_movie())
    with_one = selects_for_listing()
    for _ in range(5):
        add_review(db, alice, make_movie())

    assert len(selects_for_listing()) == len(with_one) == 3  # kullanıcı + count + sayfa


# --- /users/me rotaları {username}'den önce eşleşir ---------------------------------


def test_my_reviews_include_movie_fields_and_require_token(client, db, make_movie, alice):
    add_review(db, alice, make_movie("Mine", poster_path="/mine.jpg"))

    body = client.get("/users/me/reviews", headers=alice.headers).json()

    assert body["total"] == 1
    item = body["items"][0]
    assert item["username"] == "alice"
    assert item["movie_title"] == "Mine"
    assert item["movie_poster_path"] == "/mine.jpg"
    assert "movie_release_date" in item
    assert client.get("/users/me/reviews").status_code == 401


def test_users_me_still_returns_private_user(client, alice):
    response = client.get("/users/me", headers=alice.headers)

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice"
    assert "review_count" not in body
    assert client.get("/users/me").status_code == 401


def test_users_me_includes_profile_fields(client, db, alice):
    alice.display_name = "Alice A."
    db.flush()

    body = client.get("/users/me", headers=alice.headers).json()

    assert body["display_name"] == "Alice A."
    assert body["bio"] is None
    assert body["avatar_url"] is None


def test_public_profile_returns_display_name_and_bio(client, db, alice):
    alice.display_name = "Alice A."
    alice.bio = "Film sever."
    db.flush()

    body = client.get("/users/alice").json()

    assert body["display_name"] == "Alice A."
    assert body["bio"] == "Film sever."


# --- PATCH /users/me ---------------------------------------------------------------


def patch_me(client, user, **payload):
    return client.patch("/users/me", json=payload, headers=user.headers)


def test_patch_me_partial_update_keeps_other_fields(client, db, alice):
    alice.bio = "Eski bio"
    db.flush()

    response = patch_me(client, alice, display_name="Alice A.")

    assert response.status_code == 200
    body = response.json()
    assert body["display_name"] == "Alice A."
    assert body["bio"] == "Eski bio"
    assert body["username"] == "alice"
    assert body["email"] == "alice@example.com"


@pytest.mark.parametrize("blank", ["", "   "])
def test_patch_me_blank_bio_and_display_name_become_null(client, db, alice, blank):
    alice.display_name = "Alice A."
    alice.bio = "Eski bio"
    db.flush()

    body = patch_me(client, alice, display_name=blank, bio=blank).json()

    assert body["display_name"] is None
    assert body["bio"] is None


def test_patch_me_null_clears_bio(client, db, alice):
    alice.bio = "Eski bio"
    db.flush()

    assert patch_me(client, alice, bio=None).json()["bio"] is None


def test_patch_me_empty_body_is_422(client, alice):
    response = patch_me(client, alice)

    assert response.status_code == 422


def test_patch_me_null_username_is_422(client, alice):
    assert patch_me(client, alice, username=None).status_code == 422


@pytest.mark.parametrize(
    ("field", "value"),
    [("username", "ab"), ("username", "x" * 51), ("display_name", "x" * 51), ("bio", "x" * 501)],
)
def test_patch_me_length_limits_are_422(client, alice, field, value):
    response = patch_me(client, alice, **{field: value})

    assert response.status_code == 422
    assert response.json()["detail"].startswith(f"{field}:")


@pytest.mark.parametrize("username", ["me", "Me"])
def test_patch_me_reserved_username_is_422(client, alice, username):
    assert patch_me(client, alice, username=username).status_code == 422


def test_patch_me_username_change_keeps_old_token_valid(client, alice):
    response = patch_me(client, alice, username="alice_new")

    assert response.status_code == 200
    assert response.json()["username"] == "alice_new"
    me = client.get("/users/me", headers=alice.headers)
    assert me.status_code == 200
    assert me.json()["username"] == "alice_new"
    assert client.get("/users/alice_new").status_code == 200
    assert client.get("/users/alice").status_code == 404


def test_patch_me_case_only_username_change_is_allowed(client, alice):
    response = patch_me(client, alice, username="Alice")

    assert response.status_code == 200
    assert response.json()["username"] == "Alice"


@pytest.mark.parametrize("taken", ["alice", "Alice", "ALICE"])
def test_patch_me_username_taken_is_409(client, alice, bob, taken):
    response = patch_me(client, bob, username=taken)

    assert response.status_code == 409
    assert response.json() == {"detail": "Bu kullanıcı adı zaten kullanımda"}


def test_patch_me_without_token_is_401(client):
    assert client.patch("/users/me", json={"bio": "x"}).status_code == 401


def test_patch_me_updates_updated_at(client, db, alice):
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    db.execute(update(User).where(User.id == alice.id).values(updated_at=old))

    patch_me(client, alice, bio="Yeni bio")

    db.expire_all()
    assert db.get(User, alice.id).updated_at > old
