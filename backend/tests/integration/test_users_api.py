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
