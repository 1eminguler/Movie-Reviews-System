from contextlib import nullcontext
from decimal import Decimal
from itertools import count

import pytest
from sqlalchemy import select, update

from app.core.enums import SentimentLabel, SentimentStatus
from app.models import Movie, Review, User
from app.scripts.analyze_pending import Options, main, run
from app.services.sentiment import (
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    UnavailableProvider,
)

pytestmark = pytest.mark.integration

_ids = count(1)


@pytest.fixture
def make_movie(db):
    def factory(review_count=0):
        """`review_count` adet metinsiz (skipped) yorumla popülerlik verir; trigger sayar."""
        movie = Movie(tmdb_id=960_000 + next(_ids), title=f"Batch Movie {next(_ids)}")
        db.add(movie)
        db.flush()
        for _ in range(review_count):
            add_review(db, movie, None)
        return movie

    return factory


def add_review(db, movie, text, rating=3):
    name = f"batch_{next(_ids)}"
    user = User(username=name, email=f"{name}@example.com", password_hash="x")
    db.add(user)
    db.flush()
    review = Review(movie_id=movie.id, user_id=user.id, rating=rating, review_text=text)
    db.add(review)
    db.flush()
    return review


@pytest.fixture
def movie(make_movie):
    return make_movie()


@pytest.fixture
def execute(db, sentiment):
    sleeps: list[float] = []

    def runner(**options):
        options.setdefault("sleep", 0)
        summary = run(
            Options(**options),
            provider=sentiment,
            session_factory=lambda: nullcontext(db),
            sleep=sleeps.append,
        )
        db.expire_all()
        return summary

    runner.sleeps = sleeps
    return runner


def status_of(db, review):
    db.expire_all()
    return db.execute(
        select(Review.sentiment_status, Review.sentiment_label, Review.sentiment_score).where(
            Review.id == review.id
        )
    ).one()


def sent_ids(sentiment):
    return [review_id for batch in sentiment.batch_calls for review_id, _ in batch]


def test_batch_success_writes_label_score_done(db, movie, sentiment, execute):
    first = add_review(db, movie, "Harika")
    second = add_review(db, movie, "Berbat", rating=5)
    sentiment.results = {second.id: SentimentResult(label=SentimentLabel.NEGATIVE, score=0.81)}

    summary = execute(batch_size=20)

    assert sentiment.batch_calls == [[(first.id, "Harika"), (second.id, "Berbat")]]
    assert status_of(db, first) == ("done", SentimentLabel.POSITIVE, Decimal("0.90"))
    assert status_of(db, second) == ("done", SentimentLabel.NEGATIVE, Decimal("0.81"))
    assert (summary.processed, summary.done, summary.failed) == (2, 2, 0)
    assert summary.remaining_pending == 0
    assert not summary.rate_limited


def test_reviews_are_split_into_batches_with_sleep_between(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(5)]

    execute(batch_size=2, sleep=4)

    assert [len(batch) for batch in sentiment.batch_calls] == [2, 2, 1]
    assert sent_ids(sentiment) == [r.id for r in reviews]
    assert execute.sleeps == [4, 4]


def test_missing_ids_stay_pending_others_are_written(db, movie, sentiment, execute):
    answered = add_review(db, movie, "Güzel")
    missing = add_review(db, movie, "Kayıp")
    sentiment.omit_ids = {missing.id}

    summary = execute()

    assert status_of(db, answered).sentiment_status == "done"
    assert status_of(db, missing) == ("pending", None, None)
    assert (summary.done, summary.failed, summary.left_pending) == (1, 0, 1)
    assert summary.remaining_pending == 1


def test_other_error_marks_only_that_batch_failed(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    sentiment.batch_errors = {0: SentimentError("Gemini API hatası (500)")}

    summary = execute(batch_size=2)

    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "failed",
        "failed",
        "done",
        "done",
    ]
    assert (summary.processed, summary.done, summary.failed) == (4, 2, 2)


def test_rate_limit_stops_without_marking_anything_failed(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(6)]
    sentiment.batch_errors = {1: SentimentRateLimitError("429")}

    summary = execute(batch_size=2)

    assert len(sentiment.batch_calls) == 2
    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "done",
        "done",
        "pending",
        "pending",
        "pending",
        "pending",
    ]
    assert summary.rate_limited
    assert (summary.processed, summary.done, summary.failed) == (2, 2, 0)
    assert summary.remaining_pending == 4


def test_next_run_continues_where_previous_stopped(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    sentiment.batch_errors = {1: SentimentRateLimitError("429")}
    execute(batch_size=2)

    sentiment.batch_calls.clear()
    sentiment.batch_errors = {}
    summary = execute(batch_size=2)

    assert sent_ids(sentiment) == [reviews[2].id, reviews[3].id]
    assert summary.remaining_pending == 0


def test_popular_movies_first_then_review_id(db, make_movie, sentiment, execute):
    quiet = make_movie(review_count=0)
    popular = make_movie(review_count=3)
    medium = make_movie(review_count=1)
    q1 = add_review(db, quiet, "q1")
    p1 = add_review(db, popular, "p1")
    m1 = add_review(db, medium, "m1")
    p2 = add_review(db, popular, "p2")

    execute()

    assert sent_ids(sentiment) == [p1.id, p2.id, m1.id, q1.id]


def test_limit_caps_reviews_per_run(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(5)]

    summary = execute(limit=3, batch_size=2)

    assert sent_ids(sentiment) == [r.id for r in reviews[:3]]
    assert summary.processed == 3
    assert summary.remaining_pending == 2


def test_movie_id_only_processes_that_movie(db, make_movie, sentiment, execute):
    target = make_movie()
    other = make_movie(review_count=5)
    wanted = add_review(db, target, "hedef")
    add_review(db, other, "başka")

    summary = execute(movie_id=target.id)

    assert sent_ids(sentiment) == [wanted.id]
    assert summary.remaining_pending == 0


def test_only_pending_by_default_retry_failed_includes_failed(db, movie, sentiment, execute):
    pending = add_review(db, movie, "bekleyen")
    failed = add_review(db, movie, "başarısız")
    done = add_review(db, movie, "bitmiş")
    skipped = add_review(db, movie, None)
    db.execute(
        update(Review).where(Review.id == failed.id).values(sentiment_status=SentimentStatus.FAILED)
    )
    db.execute(
        update(Review)
        .where(Review.id == done.id)
        .values(
            sentiment_status=SentimentStatus.DONE,
            sentiment_label=SentimentLabel.NEUTRAL,
            sentiment_score=0.5,
        )
    )

    execute()
    assert sent_ids(sentiment) == [pending.id]

    sentiment.batch_calls.clear()
    execute(retry_failed=True)
    assert sent_ids(sentiment) == [failed.id]
    assert status_of(db, failed).sentiment_status == "done"
    assert status_of(db, skipped).sentiment_status == "skipped"


def test_dry_run_calls_nothing_and_writes_nothing(db, movie, sentiment, execute, capsys):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(3)]

    summary = execute(dry_run=True, batch_size=2)

    assert sentiment.batch_calls == []
    assert all(status_of(db, r).sentiment_status == "pending" for r in reviews)
    assert summary.processed == 0
    assert summary.remaining_pending == 3
    assert "3 yorum" in capsys.readouterr().out


def test_text_changed_during_analysis_is_not_overwritten(db, movie, sentiment, execute):
    review = add_review(db, movie, "Eski metin")

    def edit_text():
        db.execute(update(Review).where(Review.id == review.id).values(review_text="Yeni metin"))

    sentiment.before_return = edit_text

    summary = execute()

    assert status_of(db, review) == ("pending", None, None)
    assert (summary.done, summary.left_pending) == (0, 1)


def test_text_changed_during_failed_batch_is_not_marked_failed(db, movie, sentiment, execute):
    review = add_review(db, movie, "Eski metin")

    def edit_text():
        db.execute(update(Review).where(Review.id == review.id).values(review_text="Yeni metin"))

    sentiment.before_return = edit_text
    sentiment.batch_errors = {0: SentimentError("500")}

    summary = execute()

    assert status_of(db, review).sentiment_status == "pending"
    assert summary.failed == 0


def test_summary_is_printed(db, movie, sentiment, execute, capsys):
    add_review(db, movie, "yorum")

    execute()

    out = capsys.readouterr().out
    for word in ("İşlenen", "done", "failed", "Kalan pending", "Süre"):
        assert word in out


@pytest.mark.parametrize(
    ("errors", "expected"), [({}, 0), ({0: SentimentRateLimitError("429")}, 2)]
)
def test_main_exit_codes(db, movie, sentiment, monkeypatch, errors, expected):
    add_review(db, movie, "yorum")
    sentiment.batch_errors = errors
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider", lambda settings: sentiment
    )

    assert main(["--movie-id", str(movie.id), "--sleep", "0"]) == expected


def test_main_without_api_key_refuses_to_run(db, movie, monkeypatch):
    review = add_review(db, movie, "yorum")
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: UnavailableProvider("GOOGLE_API_KEY tanımlı değil"),
    )

    assert main(["--movie-id", str(movie.id)]) == 1
    assert status_of(db, review).sentiment_status == "pending"
