from dataset import DatasetRow, rating_label, split_by_movie


def make_rows(n_movies=500, per_movie=3, start_id=1):
    rows = []
    for movie_id in range(1, n_movies + 1):
        for _ in range(per_movie):
            rows.append(
                DatasetRow(
                    id=start_id + len(rows),
                    movie_id=movie_id,
                    review_text=f"text {len(rows)}",
                    rating=3,
                    sentiment_label="neutral",
                    sentiment_score=0.5,
                )
            )
    return rows


def test_split_has_no_movie_leakage():
    train, validation = split_by_movie(make_rows())

    assert {r.movie_id for r in train}.isdisjoint({r.movie_id for r in validation})
    assert len(train) + len(validation) == 1500


def test_split_is_roughly_90_10_by_movie():
    _, validation = split_by_movie(make_rows(n_movies=2000, per_movie=1))

    assert 0.08 < len(validation) / 2000 < 0.12


def test_split_is_reproducible_and_order_independent():
    rows = make_rows()

    assert split_by_movie(rows) == split_by_movie(list(reversed(rows)))
    assert split_by_movie(rows, random_state=1) != split_by_movie(rows)


def test_movies_keep_their_side_when_dataset_grows():
    small = make_rows(n_movies=300)
    grown = small + make_rows(n_movies=600, per_movie=2, start_id=10_000)
    val_small = {r.movie_id for r in split_by_movie(small)[1]}
    val_grown = {r.movie_id for r in split_by_movie(grown)[1]}

    assert val_small == {m for m in val_grown if m <= 300}


def test_rating_label():
    assert [rating_label(r) for r in (1, 2, 3, 4, 5)] == [
        "negative",
        "negative",
        "neutral",
        "positive",
        "positive",
    ]
