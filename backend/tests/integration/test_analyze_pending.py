from contextlib import nullcontext
from decimal import Decimal
from itertools import count

import pytest
from sqlalchemy import select, update

from app.core.enums import SentimentLabel, SentimentStatus
from app.models import Movie, Review, User
from app.scripts.analyze_pending import Options, main, run
from app.services.sentiment import (
    FallbackProvider,
    LocalProvider,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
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


def test_corrupt_response_marks_only_that_batch_failed_without_retry(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    sentiment.batch_errors = {0: SentimentError("Gemini geçersiz yanıt döndürdü")}

    summary = execute(batch_size=2)

    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "failed",
        "failed",
        "done",
        "done",
    ]
    assert (summary.processed, summary.done, summary.failed) == (4, 2, 2)
    assert len(sentiment.batch_calls) == 2
    assert (summary.transient_errors, summary.retries) == (0, 0)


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
    sentiment.batch_errors = {0: SentimentError("Gemini geçersiz yanıt döndürdü")}

    summary = execute()

    assert status_of(db, review).sentiment_status == "pending"
    assert summary.failed == 0


def test_summary_is_printed(db, movie, sentiment, execute, capsys):
    add_review(db, movie, "yorum")

    execute()

    out = capsys.readouterr().out
    for word in (
        "İşlenen",
        "done",
        "failed",
        "geçici hata",
        "yeniden deneme",
        "Kalan pending",
        "Süre",
        "bu batch'te pending kalan: 0",
    ):
        assert word in out


def test_default_batch_size_is_10():
    assert Options().batch_size == 10


# --- Geçici hatalar (5xx, timeout, ağ) ----------------------------------------------


def transient(message="Gemini API hatası (503)"):
    return SentimentTransientError(message)


def within_jitter(actual, base):
    return base * 0.8 <= actual <= base * 1.2


def test_transient_error_is_retried_with_backoff_then_succeeds(db, movie, sentiment, execute):
    review = add_review(db, movie, "yorum")
    sentiment.batch_errors = {0: transient(), 1: transient()}

    summary = execute()

    assert len(sentiment.batch_calls) == 3
    assert status_of(db, review).sentiment_status == "done"
    assert (summary.done, summary.failed, summary.left_pending) == (1, 0, 0)
    assert (summary.transient_errors, summary.retries) == (2, 2)
    assert len(execute.sleeps) == 2
    assert within_jitter(execute.sleeps[0], 5)
    assert within_jitter(execute.sleeps[1], 15)


def test_transient_error_four_times_leaves_batch_pending(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(2)]
    sentiment.batch_errors = {i: transient() for i in range(4)}

    summary = execute()

    assert len(sentiment.batch_calls) == 4
    assert all(status_of(db, r) == ("pending", None, None) for r in reviews)
    assert (summary.done, summary.failed, summary.left_pending) == (0, 0, 2)
    assert (summary.transient_errors, summary.retries) == (4, 3)
    assert len(execute.sleeps) == 3
    assert all(within_jitter(s, base) for s, base in zip(execute.sleeps, (5, 15, 45)))
    assert summary.remaining_pending == 2
    assert not summary.service_unavailable


def test_timeout_leaves_batch_pending_and_next_batch_continues(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    timeout = SentimentTransientError("Gemini'ye ulaşılamadı: ReadTimeout")
    sentiment.batch_errors = {i: timeout for i in range(4)}

    summary = execute(batch_size=2)

    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "pending",
        "pending",
        "done",
        "done",
    ]
    assert (summary.done, summary.failed, summary.left_pending) == (2, 0, 2)


def test_three_consecutive_transient_batches_stop_the_run(db, movie, sentiment, execute, capsys):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(8)]
    sentiment.batch_errors = {i: transient() for i in range(12)}

    summary = execute(batch_size=2)

    assert len(sentiment.batch_calls) == 12
    assert reviews[6].id not in sent_ids(sentiment)
    assert all(status_of(db, r).sentiment_status == "pending" for r in reviews)
    assert summary.service_unavailable
    assert (summary.failed, summary.left_pending, summary.remaining_pending) == (0, 6, 8)
    assert "Üst üste 3 batch" in capsys.readouterr().out


def test_successful_batch_resets_transient_streak(db, movie, sentiment, execute):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    # batch 1: çağrı 0-3 geçici, batch 2: 4 başarılı, batch 3: 5-8 geçici, batch 4: 9-12 geçici
    sentiment.batch_errors = {i: transient() for i in [0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12]}

    summary = execute(batch_size=1)

    assert len(sentiment.batch_calls) == 13
    assert not summary.service_unavailable
    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "pending",
        "done",
        "pending",
        "pending",
    ]


def test_rate_limit_during_retry_still_stops_without_failing(db, movie, sentiment, execute):
    review = add_review(db, movie, "yorum")
    sentiment.batch_errors = {0: transient(), 1: SentimentRateLimitError("429")}

    summary = execute()

    assert len(sentiment.batch_calls) == 2
    assert summary.rate_limited
    assert status_of(db, review).sentiment_status == "pending"
    assert summary.failed == 0


def test_keyboard_interrupt_leaves_current_batch_pending_and_prints_summary(
    db, movie, sentiment, execute, capsys
):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(4)]
    sentiment.batch_errors = {1: KeyboardInterrupt()}

    summary = execute(batch_size=2)

    assert summary.interrupted
    assert [status_of(db, r).sentiment_status for r in reviews] == [
        "done",
        "done",
        "pending",
        "pending",
    ]
    assert summary.remaining_pending == 2
    out = capsys.readouterr().out
    assert "Ctrl+C" in out
    assert "İşlenen: 2" in out


# --- main() -------------------------------------------------------------------------


@pytest.fixture
def patched_main(db, sentiment, monkeypatch):
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider", lambda settings: sentiment
    )
    monkeypatch.setattr("app.scripts.analyze_pending.time.sleep", lambda seconds: None)


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        ({}, 0),
        ({0: SentimentRateLimitError("429")}, 2),
        ({i: SentimentTransientError("503") for i in range(12)}, 3),
        ({0: KeyboardInterrupt()}, 130),
    ],
)
def test_main_exit_codes(db, movie, sentiment, patched_main, errors, expected):
    for i in range(3):
        add_review(db, movie, f"yorum {i}")
    sentiment.batch_errors = errors

    assert main(["--movie-id", str(movie.id), "--batch-size", "1", "--sleep", "0"]) == expected


def test_main_without_api_key_refuses_to_run(db, movie, monkeypatch):
    review = add_review(db, movie, "yorum")
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: UnavailableProvider("GOOGLE_API_KEY tanımlı değil"),
    )

    assert main(["--movie-id", str(movie.id)]) == 1
    assert status_of(db, review).sentiment_status == "pending"


# --- Yerel sağlayıcı ------------------------------------------------------------------


class FakeLocalProvider(LocalProvider):
    kind = "fake"
    name = "Sahte yerel model"

    def __init__(self, sentiment, error=None):
        super().__init__(path=None)
        self.sentiment = sentiment
        self.error = error

    def load(self):
        if self.error is not None:
            raise self.error

    def analyze_batch(self, items):
        return self.sentiment.analyze_batch(items)


def test_local_provider_runs_without_sleep_by_default(db, movie, sentiment, monkeypatch, capsys):
    reviews = [add_review(db, movie, f"yorum {i}") for i in range(3)]
    sleeps: list[float] = []
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: FakeLocalProvider(sentiment),
    )
    monkeypatch.setattr("app.scripts.analyze_pending.time.sleep", sleeps.append)

    assert main(["--movie-id", str(movie.id), "--batch-size", "1"]) == 0

    assert sleeps == []
    assert len(sentiment.batch_calls) == 3
    assert all(status_of(db, r).sentiment_status == "done" for r in reviews)


def test_local_provider_explicit_sleep_is_respected(db, movie, sentiment, monkeypatch):
    for i in range(2):
        add_review(db, movie, f"yorum {i}")
    sleeps: list[float] = []
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: FakeLocalProvider(sentiment),
    )
    monkeypatch.setattr("app.scripts.analyze_pending.time.sleep", sleeps.append)

    assert main(["--movie-id", str(movie.id), "--batch-size", "1", "--sleep", "2"]) == 0
    assert sleeps == [2.0]


def test_gemini_default_sleep_is_4(db, movie, sentiment, patched_main, monkeypatch):
    for i in range(2):
        add_review(db, movie, f"yorum {i}")
    sleeps: list[float] = []
    monkeypatch.setattr("app.scripts.analyze_pending.time.sleep", sleeps.append)

    assert main(["--movie-id", str(movie.id), "--batch-size", "1"]) == 0
    assert sleeps == [4.0]


def test_local_model_missing_refuses_to_run(db, movie, sentiment, monkeypatch, capsys):
    review = add_review(db, movie, "yorum")
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: FakeLocalProvider(sentiment, SentimentError("XLM-R modeli bulunamadı")),
    )

    assert main(["--movie-id", str(movie.id)]) == 1
    assert "XLM-R modeli bulunamadı" in capsys.readouterr().err
    assert sentiment.batch_calls == []
    assert status_of(db, review).sentiment_status == "pending"


def test_local_model_missing_dry_run_still_works(db, movie, sentiment, monkeypatch, capsys):
    add_review(db, movie, "yorum")
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: FakeLocalProvider(sentiment, SentimentError("yok")),
    )

    assert main(["--movie-id", str(movie.id), "--dry-run"]) == 0
    assert "Kuru çalıştırma: 1 yorum" in capsys.readouterr().out


# --- Yedek zincir ---------------------------------------------------------------------


class Backup:
    """Yedek sağlayıcı: her yorumu negative döndürür ya da verilen hatayı fırlatır."""

    def __init__(self, error=None):
        self.error = error
        self.batch_calls: list[list[tuple[int, str]]] = []

    def analyze_batch(self, items):
        self.batch_calls.append(list(items))
        if self.error is not None:
            raise self.error
        return {i: SentimentResult(label=SentimentLabel.NEGATIVE, score=0.7) for i, _ in items}


@pytest.fixture
def patched_chain(db, sentiment, monkeypatch):
    def install(backup):
        monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
        monkeypatch.setattr(
            "app.scripts.analyze_pending.build_sentiment_provider",
            lambda settings: FallbackProvider(("gemini", sentiment), [("groq", backup)]),
        )
        monkeypatch.setattr("app.scripts.analyze_pending.time.sleep", lambda seconds: None)
        return backup

    return install


def test_fallback_chain_is_printed_and_backup_answers_on_429(
    db, movie, sentiment, patched_chain, capsys
):
    review = add_review(db, movie, "yorum")
    backup = patched_chain(Backup())
    sentiment.batch_errors = {0: SentimentRateLimitError("Gemini kotası doldu (429)")}

    assert main(["--movie-id", str(movie.id)]) == 0

    assert "Duygu sağlayıcısı: gemini → groq" in capsys.readouterr().out
    assert len(sentiment.batch_calls) == 1
    assert len(backup.batch_calls) == 1
    row = status_of(db, review)
    assert (row.sentiment_status, row.sentiment_label) == ("done", "negative")


def test_fallback_chain_all_rate_limited_exits_2_without_failing(
    db, movie, sentiment, patched_chain
):
    review = add_review(db, movie, "yorum")
    patched_chain(Backup(SentimentRateLimitError("Groq kotası doldu (429)")))
    sentiment.batch_errors = {0: SentimentRateLimitError("Gemini kotası doldu (429)")}

    assert main(["--movie-id", str(movie.id)]) == 2
    assert status_of(db, review).sentiment_status == "pending"


def test_fallback_chain_permanent_primary_error_skips_backup(db, movie, sentiment, patched_chain):
    review = add_review(db, movie, "yorum")
    backup = patched_chain(Backup())
    sentiment.batch_errors = {0: SentimentError("Gemini geçersiz yanıt döndürdü")}

    assert main(["--movie-id", str(movie.id)]) == 0
    assert backup.batch_calls == []
    assert status_of(db, review).sentiment_status == "failed"


def test_unavailable_primary_in_chain_refuses_to_run(db, movie, sentiment, monkeypatch, capsys):
    review = add_review(db, movie, "yorum")
    monkeypatch.setattr("app.scripts.analyze_pending.SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(
        "app.scripts.analyze_pending.build_sentiment_provider",
        lambda settings: FallbackProvider(
            ("gemini", UnavailableProvider("GOOGLE_API_KEY tanımlı değil")), [("groq", sentiment)]
        ),
    )

    assert main(["--movie-id", str(movie.id)]) == 1
    assert "GOOGLE_API_KEY tanımlı değil" in capsys.readouterr().err
    assert sentiment.batch_calls == []
    assert status_of(db, review).sentiment_status == "pending"
