from datetime import datetime, timedelta, timezone
from itertools import count

import pytest
from sqlalchemy import event, select, update

from app.core.security import create_access_token
from app.models import List, ListItem, Movie, User

pytestmark = pytest.mark.integration

_ids = count(1)

LIST_NOT_FOUND = {"detail": "Liste bulunamadı"}


@pytest.fixture
def make_movie(db):
    def factory(title="List Movie", poster_path=None):
        movie = Movie(tmdb_id=980_000 + next(_ids), title=title, poster_path=poster_path)
        db.add(movie)
        db.flush()
        return movie

    return factory


@pytest.fixture
def make_user(db):
    def factory(name):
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


def make_list(db, user, name="Favoriler", visibility="private", description=None):
    lst = List(user_id=user.id, name=name, visibility=visibility, description=description)
    db.add(lst)
    db.flush()
    return lst


def builtin(db, user, kind):
    return db.scalar(select(List).where(List.user_id == user.id, List.kind == kind))


def add_item(db, lst, movie, added_at=None):
    item = ListItem(list_id=lst.id, movie_id=movie.id)
    db.add(item)
    db.flush()
    if added_at is not None:
        db.execute(
            update(ListItem)
            .where(ListItem.list_id == lst.id, ListItem.movie_id == movie.id)
            .values(added_at=added_at)
        )
    return item


@pytest.fixture
def statements(test_engine):
    executed = []

    def record(conn, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    event.listen(test_engine, "before_cursor_execute", record)
    yield executed
    event.remove(test_engine, "before_cursor_execute", record)


def selects(statements):
    return [s for s in statements if s.lstrip().upper().startswith("SELECT")]


BAD_TOKEN = {"Authorization": "Bearer not-a-valid-token"}


# --- GET /users/{username}/lists ---------------------------------------------------


def test_user_lists_guest_sees_only_public(client, db, alice):
    public = make_list(db, alice, "Açık", visibility="public")
    make_list(db, alice, "Gizli")

    response = client.get("/users/alice/lists")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [public.id]


def test_user_lists_other_user_sees_only_public(client, db, alice, bob):
    public = make_list(db, alice, "Açık", visibility="public")
    make_list(db, alice, "Gizli")

    body = client.get("/users/alice/lists", headers=bob.headers).json()

    assert [item["id"] for item in body] == [public.id]


def test_user_lists_owner_sees_all_builtins_first(client, db, alice):
    custom = make_list(db, alice, "Gizli")

    body = client.get("/users/alice/lists", headers=alice.headers).json()

    assert [item["kind"] for item in body] == ["watched", "watchlist", "custom"]
    assert body[2]["id"] == custom.id


def test_user_lists_summary_shape_and_item_count(client, db, make_movie, alice):
    lst = make_list(db, alice, "Açık", visibility="public", description="Açıklama")
    add_item(db, lst, make_movie())
    add_item(db, lst, make_movie())

    (item,) = client.get("/users/alice/lists").json()

    assert set(item) == {
        "id",
        "name",
        "description",
        "kind",
        "visibility",
        "item_count",
        "updated_at",
        "preview_posters",
    }
    assert item["name"] == "Açık"
    assert item["description"] == "Açıklama"
    assert item["kind"] == "custom"
    assert item["visibility"] == "public"
    assert item["item_count"] == 2


def test_user_lists_missing_user_is_404(client):
    response = client.get("/users/no_such_user_xyz/lists")

    assert response.status_code == 404
    assert response.json() == {"detail": "Kullanıcı bulunamadı"}


def test_user_lists_invalid_token_is_401(client, alice):
    assert client.get("/users/alice/lists", headers=BAD_TOKEN).status_code == 401


def test_user_lists_preview_posters_newest_first_max_four(client, db, make_movie, alice):
    lst = make_list(db, alice, "Afişler", visibility="public")
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for day in range(6):
        add_item(
            db, lst, make_movie(poster_path=f"/p{day}.jpg"), added_at=base + timedelta(days=day)
        )
    add_item(db, lst, make_movie(), added_at=base + timedelta(days=10))  # afişsiz film atlanır

    (item,) = client.get("/users/alice/lists").json()

    assert item["item_count"] == 7
    assert item["preview_posters"] == ["/p5.jpg", "/p4.jpg", "/p3.jpg", "/p2.jpg"]


def test_user_lists_empty_list_has_no_preview_posters(client, db, alice):
    make_list(db, alice, "Boş", visibility="public")

    (item,) = client.get("/users/alice/lists").json()

    assert item["preview_posters"] == []


def test_user_lists_query_count_is_constant(client, db, make_movie, alice, statements):
    def run():
        db.expire_all()
        statements.clear()
        assert client.get("/users/alice/lists", headers=alice.headers).status_code == 200
        return selects(statements)

    first = make_list(db, alice, "L0")
    add_item(db, first, make_movie())
    baseline = run()
    for i in range(1, 5):
        lst = make_list(db, alice, f"L{i}")
        add_item(db, lst, make_movie())
        add_item(db, lst, make_movie())

    assert len(run()) == len(baseline) == 3  # token sahibi + profil sahibi + listeler


# --- GET /lists/{id} ---------------------------------------------------------------


def test_private_list_is_404_for_guest_and_other_user(client, db, alice, bob):
    lst = make_list(db, alice)

    guest = client.get(f"/lists/{lst.id}")
    other = client.get(f"/lists/{lst.id}", headers=bob.headers)

    assert guest.status_code == other.status_code == 404
    assert guest.json() == other.json() == LIST_NOT_FOUND


def test_private_list_is_visible_to_owner(client, db, alice):
    lst = make_list(db, alice)

    response = client.get(f"/lists/{lst.id}", headers=alice.headers)

    assert response.status_code == 200
    assert response.json()["id"] == lst.id


def test_public_list_is_visible_to_guest(client, db, alice):
    lst = make_list(db, alice, visibility="public")

    assert client.get(f"/lists/{lst.id}").status_code == 200


def test_missing_list_is_404(client):
    response = client.get("/lists/999999999")

    assert response.status_code == 404
    assert response.json() == LIST_NOT_FOUND


def test_list_detail_invalid_token_is_401(client, db, alice):
    lst = make_list(db, alice, visibility="public")

    assert client.get(f"/lists/{lst.id}", headers=BAD_TOKEN).status_code == 401


def test_list_detail_shape_and_items_newest_first(client, db, make_movie, alice):
    lst = make_list(db, alice, visibility="public")
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    old = make_movie("Old")
    new = make_movie("New")
    add_item(db, lst, old, added_at=base)
    add_item(db, lst, new, added_at=base + timedelta(days=1))

    body = client.get(f"/lists/{lst.id}").json()

    assert body["owner_username"] == "alice"
    assert body["item_count"] == 2
    assert body["preview_posters"] == []
    assert body["kind"] == "custom"
    items = body["items"]
    assert items["total"] == 2
    assert items["page"] == 1
    assert items["page_size"] == 20
    assert [m["id"] for m in items["items"]] == [new.id, old.id]
    movie = items["items"][0]
    assert movie["title"] == "New"
    assert movie["genre_ids"] == []
    assert movie["review_count"] == 0


def test_list_detail_pagination(client, db, make_movie, alice):
    lst = make_list(db, alice, visibility="public")
    for _ in range(3):
        add_item(db, lst, make_movie())

    items = client.get(f"/lists/{lst.id}?page=2&page_size=1").json()["items"]

    assert len(items["items"]) == 1
    assert items["total"] == 3
    assert items["page"] == 2
    assert items["page_size"] == 1


def test_list_detail_query_count_is_constant(client, db, make_movie, alice, statements):
    lst = make_list(db, alice)
    url = f"/lists/{lst.id}"
    headers = alice.headers

    def run():
        db.expire_all()
        statements.clear()
        assert client.get(url, headers=headers).status_code == 200
        return selects(statements)

    add_item(db, lst, make_movie())
    baseline = run()
    for _ in range(5):
        add_item(db, lst, make_movie())

    assert len(run()) == len(baseline) == 3  # token sahibi + liste + filmler


# --- POST /lists -------------------------------------------------------------------


def test_create_list_returns_custom_summary(client, alice):
    response = client.post(
        "/lists",
        json={"name": "İzlenecekler 2026", "description": "Not", "visibility": "public"},
        headers=alice.headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "İzlenecekler 2026"
    assert body["description"] == "Not"
    assert body["visibility"] == "public"
    assert body["kind"] == "custom"
    assert body["item_count"] == 0
    assert body["preview_posters"] == []
    assert body["updated_at"]


def test_create_list_ignores_kind_and_defaults_private(client, alice):
    body = client.post(
        "/lists", json={"name": "Yeni", "kind": "watched"}, headers=alice.headers
    ).json()

    assert body["kind"] == "custom"
    assert body["visibility"] == "private"


@pytest.mark.parametrize("blank", ["", "   "])
def test_create_list_blank_description_becomes_null(client, alice, blank):
    body = client.post(
        "/lists", json={"name": "Yeni", "description": blank}, headers=alice.headers
    ).json()

    assert body["description"] is None


@pytest.mark.parametrize("name", ["", "   ", None, "x" * 101])
def test_create_list_invalid_name_is_422(client, alice, name):
    response = client.post("/lists", json={"name": name}, headers=alice.headers)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("name:")


def test_create_list_duplicate_name_is_409(client, db, alice):
    make_list(db, alice, "Favoriler")

    response = client.post("/lists", json={"name": "Favoriler"}, headers=alice.headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Bu adla bir listeniz zaten var"}


def test_create_list_same_name_as_other_users_list_is_allowed(client, db, alice, bob):
    make_list(db, bob, "Favoriler")

    response = client.post("/lists", json={"name": "Favoriler"}, headers=alice.headers)

    assert response.status_code == 201


def test_create_list_requires_token(client):
    assert client.post("/lists", json={"name": "Yeni"}).status_code == 401


# --- PATCH /lists/{id} -------------------------------------------------------------


def test_patch_list_partial_update(client, db, alice):
    lst = make_list(db, alice, "Eski", description="Açıklama")

    response = client.patch(
        f"/lists/{lst.id}", json={"name": "Yeni", "visibility": "public"}, headers=alice.headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Yeni"
    assert body["visibility"] == "public"
    assert body["description"] == "Açıklama"
    assert body["kind"] == "custom"


def test_patch_list_blank_description_clears_it(client, db, alice):
    lst = make_list(db, alice, description="Açıklama")

    body = client.patch(
        f"/lists/{lst.id}", json={"description": "  "}, headers=alice.headers
    ).json()

    assert body["description"] is None


@pytest.mark.parametrize("payload", [{}, {"name": None}, {"name": " "}, {"visibility": None}])
def test_patch_list_invalid_payload_is_422(client, db, alice, payload):
    lst = make_list(db, alice)

    response = client.patch(f"/lists/{lst.id}", json=payload, headers=alice.headers)

    assert response.status_code == 422


def test_patch_builtin_list_visibility_is_allowed(client, db, alice):
    watched = builtin(db, alice, "watched")

    response = client.patch(
        f"/lists/{watched.id}", json={"visibility": "public"}, headers=alice.headers
    )

    assert response.status_code == 200
    assert response.json()["visibility"] == "public"
    assert response.json()["name"] == "Watched"


@pytest.mark.parametrize("payload", [{"name": "İzlediklerim"}, {"description": "Not"}])
def test_patch_builtin_list_name_or_description_is_422(client, db, alice, payload):
    watchlist = builtin(db, alice, "watchlist")

    response = client.patch(f"/lists/{watchlist.id}", json=payload, headers=alice.headers)

    assert response.status_code == 422
    assert response.json() == {"detail": "Hazır listelerde yalnızca görünürlük değiştirilebilir"}


def test_patch_list_duplicate_name_is_409(client, db, alice):
    make_list(db, alice, "Birinci")
    second = make_list(db, alice, "İkinci")

    response = client.patch(f"/lists/{second.id}", json={"name": "Birinci"}, headers=alice.headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Bu adla bir listeniz zaten var"}


def test_patch_other_users_list_is_404(client, db, alice, bob):
    lst = make_list(db, alice, visibility="public")

    response = client.patch(f"/lists/{lst.id}", json={"name": "Hack"}, headers=bob.headers)

    assert response.status_code == 404
    assert response.json() == LIST_NOT_FOUND


# --- DELETE /lists/{id} ------------------------------------------------------------


def test_delete_custom_list(client, db, alice):
    lst = make_list(db, alice)
    list_id = lst.id

    response = client.delete(f"/lists/{list_id}", headers=alice.headers)

    assert response.status_code == 204
    db.expire_all()
    assert db.get(List, list_id) is None


@pytest.mark.parametrize("kind", ["watched", "watchlist"])
def test_delete_builtin_list_is_409(client, db, alice, kind):
    lst = builtin(db, alice, kind)

    response = client.delete(f"/lists/{lst.id}", headers=alice.headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Hazır listeler silinemez"}


def test_delete_other_users_list_is_404(client, db, alice, bob):
    lst = make_list(db, alice, visibility="public")

    response = client.delete(f"/lists/{lst.id}", headers=bob.headers)

    assert response.status_code == 404
    db.expire_all()
    assert db.get(List, lst.id) is not None


def test_delete_list_requires_token(client, db, alice):
    lst = make_list(db, alice)

    assert client.delete(f"/lists/{lst.id}").status_code == 401


# --- POST /lists/{id}/items --------------------------------------------------------


def test_add_item(client, db, make_movie, alice):
    lst = make_list(db, alice)
    movie = make_movie()

    response = client.post(
        f"/lists/{lst.id}/items", json={"movie_id": movie.id}, headers=alice.headers
    )

    assert response.status_code == 201
    body = response.json()
    assert body["list_id"] == lst.id
    assert body["movie_id"] == movie.id
    assert body["added_at"]
    detail = client.get(f"/lists/{lst.id}", headers=alice.headers).json()
    assert detail["item_count"] == 1


def test_add_item_to_builtin_list(client, db, make_movie, alice):
    watchlist = builtin(db, alice, "watchlist")

    response = client.post(
        f"/lists/{watchlist.id}/items", json={"movie_id": make_movie().id}, headers=alice.headers
    )

    assert response.status_code == 201


def test_add_same_movie_twice_is_409(client, db, make_movie, alice):
    lst = make_list(db, alice)
    movie = make_movie()
    add_item(db, lst, movie)

    response = client.post(
        f"/lists/{lst.id}/items", json={"movie_id": movie.id}, headers=alice.headers
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Bu film zaten listede"}


def test_add_missing_movie_is_404(client, db, alice):
    lst = make_list(db, alice)

    response = client.post(
        f"/lists/{lst.id}/items", json={"movie_id": 999_999_999}, headers=alice.headers
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Film bulunamadı"}


def test_add_item_to_other_users_list_is_404(client, db, make_movie, alice, bob):
    lst = make_list(db, alice, visibility="public")

    response = client.post(
        f"/lists/{lst.id}/items", json={"movie_id": make_movie().id}, headers=bob.headers
    )

    assert response.status_code == 404
    assert response.json() == LIST_NOT_FOUND


def test_add_item_requires_token(client, db, make_movie, alice):
    lst = make_list(db, alice)

    response = client.post(f"/lists/{lst.id}/items", json={"movie_id": make_movie().id})

    assert response.status_code == 401


# --- DELETE /lists/{id}/items/{movie_id} -------------------------------------------


def test_remove_item(client, db, make_movie, alice):
    lst = make_list(db, alice)
    movie = make_movie()
    add_item(db, lst, movie)

    response = client.delete(f"/lists/{lst.id}/items/{movie.id}", headers=alice.headers)

    assert response.status_code == 204
    detail = client.get(f"/lists/{lst.id}", headers=alice.headers).json()
    assert detail["item_count"] == 0


def test_remove_item_not_in_list_is_404(client, db, make_movie, alice):
    lst = make_list(db, alice)

    response = client.delete(f"/lists/{lst.id}/items/{make_movie().id}", headers=alice.headers)

    assert response.status_code == 404
    assert response.json() == {"detail": "Film bu listede değil"}


def test_remove_item_from_other_users_list_is_404(client, db, make_movie, alice, bob):
    lst = make_list(db, alice, visibility="public")
    movie = make_movie()
    add_item(db, lst, movie)

    response = client.delete(f"/lists/{lst.id}/items/{movie.id}", headers=bob.headers)

    assert response.status_code == 404
    assert response.json() == LIST_NOT_FOUND
    db.expire_all()
    assert db.get(ListItem, (lst.id, movie.id)) is not None


# --- GET /movies/{id}/my-lists -----------------------------------------------------


def test_my_lists_contains_flags(client, db, make_movie, alice, bob):
    movie = make_movie()
    custom = make_list(db, alice, "Favoriler")
    add_item(db, custom, movie)
    add_item(db, builtin(db, alice, "watched"), make_movie())
    make_list(db, bob, "Bob'un")

    response = client.get(f"/movies/{movie.id}/my-lists", headers=alice.headers)

    assert response.status_code == 200
    body = response.json()
    assert [(item["kind"], item["contains"]) for item in body] == [
        ("watched", False),
        ("watchlist", False),
        ("custom", True),
    ]
    assert body[2] == {
        "id": custom.id,
        "name": "Favoriler",
        "kind": "custom",
        "visibility": "private",
        "contains": True,
    }


def test_my_lists_missing_movie_is_404(client, alice):
    response = client.get("/movies/999999999/my-lists", headers=alice.headers)

    assert response.status_code == 404
    assert response.json() == {"detail": "Film bulunamadı"}


def test_my_lists_requires_token(client, make_movie):
    assert client.get(f"/movies/{make_movie().id}/my-lists").status_code == 401


# --- PublicUser.list_count -----------------------------------------------------------


def test_public_profile_list_count_counts_only_public(client, db, alice):
    make_list(db, alice, "Açık 1", visibility="public")
    make_list(db, alice, "Açık 2", visibility="public")
    make_list(db, alice, "Gizli")
    builtin(db, alice, "watched").visibility = "public"
    db.flush()

    assert client.get("/users/alice").json()["list_count"] == 3
    assert client.get("/users/alice", headers=alice.headers).json()["list_count"] == 3
