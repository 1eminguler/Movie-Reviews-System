"""Bekleyen yorumları toplu duygu analizinden geçirir (PLAN.md Faz 5.4).

Kullanım: python -m app.scripts.analyze_pending [--limit 200] [--batch-size 20]
          [--movie-id ID] [--retry-failed] [--dry-run] [--sleep 4]

Çıkış kodu: 0 = tamamlandı, 1 = yapılandırma hatası, 2 = Gemini kotası doldu (429).
İlerleme ayrıca tutulmaz: kaldığı yeri `sentiment_status = 'pending'` gösterir.
"""

import argparse
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.enums import SentimentStatus
from app.db.session import SessionFactory, SessionLocal
from app.models import Movie, Review
from app.services.sentiment import (
    SentimentError,
    SentimentProvider,
    SentimentRateLimitError,
    SentimentResult,
    UnavailableProvider,
    build_sentiment_provider,
)


@dataclass(frozen=True)
class Options:
    limit: int = 200
    batch_size: int = 20
    movie_id: int | None = None
    retry_failed: bool = False
    dry_run: bool = False
    sleep: float = 4.0


@dataclass
class Summary:
    processed: int = 0
    done: int = 0
    failed: int = 0
    left_pending: int = 0
    remaining_pending: int = 0
    elapsed: float = 0.0
    rate_limited: bool = False


@dataclass(frozen=True)
class Candidate:
    id: int
    text: str
    movie_id: int
    movie_title: str


def select_candidates(session_factory: SessionFactory, options: Options) -> list[Candidate]:
    statuses = [SentimentStatus.PENDING]
    if options.retry_failed:
        statuses.append(SentimentStatus.FAILED)
    query = (
        select(Review.id, Review.review_text, Review.movie_id, Movie.title)
        .join(Movie, Movie.id == Review.movie_id)
        .where(Review.sentiment_status.in_(statuses), Review.review_text.is_not(None))
        .order_by(Movie.review_count.desc(), Review.id)
        .limit(options.limit)
    )
    if options.movie_id is not None:
        query = query.where(Review.movie_id == options.movie_id)
    with session_factory() as db:
        return [Candidate(*row) for row in db.execute(query).all()]


def count_pending(session_factory: SessionFactory, movie_id: int | None) -> int:
    query = select(func.count()).where(Review.sentiment_status == SentimentStatus.PENDING)
    if movie_id is not None:
        query = query.where(Review.movie_id == movie_id)
    with session_factory() as db:
        return db.execute(query.select_from(Review)).scalar_one()


def write_results(
    session_factory: SessionFactory,
    batch: Sequence[Candidate],
    results: dict[int, SentimentResult] | None,
) -> tuple[int, int]:
    """`results` None ise batch başarısızdır. (done, failed) sayılarını döndürür.

    Analiz sürerken metni değişen ya da silinen yorumlar güncellenmez (yarış koruması).
    """
    done = failed = 0
    with session_factory() as db:
        for candidate in batch:
            if results is None:
                values = {"sentiment_status": SentimentStatus.FAILED}
            elif candidate.id in results:
                result = results[candidate.id]
                values = {
                    "sentiment_label": result.label,
                    "sentiment_score": result.score,
                    "sentiment_status": SentimentStatus.DONE,
                }
            else:
                continue
            updated = db.execute(
                update(Review)
                .where(Review.id == candidate.id, Review.review_text == candidate.text)
                .values(**values)
            ).rowcount
            if results is None:
                failed += updated
            else:
                done += updated
        db.commit()
    return done, failed


def print_dry_run(candidates: list[Candidate], options: Options) -> None:
    batches = -(-len(candidates) // options.batch_size)
    per_movie = Counter((c.movie_id, c.movie_title) for c in candidates)
    print(
        f"Kuru çalıştırma: {len(candidates)} yorum, {batches} batch, {len(per_movie)} film. "
        "Gemini çağrılmadı, DB'ye yazılmadı."
    )
    for (movie_id, title), n in per_movie.most_common(10):
        print(f"  film {movie_id} ({title}): {n} yorum")


def print_summary(summary: Summary) -> None:
    if summary.rate_limited:
        print(
            "Gemini kotası doldu (429): durduruldu, hiçbir yorum failed yapılmadı. "
            "Sonraki çalıştırma kaldığı yerden devam eder."
        )
    print(
        f"İşlenen: {summary.processed} | done: {summary.done} | failed: {summary.failed} | "
        f"pending kaldı (yanıtsız/metni değişti): {summary.left_pending} | "
        f"Kalan pending: {summary.remaining_pending} | Süre: {summary.elapsed:.1f} sn"
    )


def run(
    options: Options,
    provider: SentimentProvider,
    session_factory: SessionFactory,
    sleep: Callable[[float], None] = time.sleep,
) -> Summary:
    started = time.monotonic()
    summary = Summary()
    candidates = select_candidates(session_factory, options)

    if options.dry_run:
        print_dry_run(candidates, options)
    else:
        batches = [
            candidates[i : i + options.batch_size]
            for i in range(0, len(candidates), options.batch_size)
        ]
        for index, batch in enumerate(batches, start=1):
            if index > 1 and options.sleep > 0:
                sleep(options.sleep)
            try:
                results = provider.analyze_batch([(c.id, c.text) for c in batch])
            except SentimentRateLimitError:
                summary.rate_limited = True
                break
            except SentimentError as exc:
                print(f"[batch {index}/{len(batches)}] hata: {exc}")
                results = None
            done, failed = write_results(session_factory, batch, results)
            summary.processed += len(batch)
            summary.done += done
            summary.failed += failed
            summary.left_pending += len(batch) - done - failed
            print(
                f"[batch {index}/{len(batches)}] {len(batch)} yorum: "
                f"{done} done, {failed} failed, {len(batch) - done - failed} pending kaldı"
            )

    summary.remaining_pending = count_pending(session_factory, options.movie_id)
    summary.elapsed = time.monotonic() - started
    print_summary(summary)
    return summary


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("1 veya daha büyük olmalı")
    return number


def non_negative_float(value: str) -> float:
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("negatif olamaz")
    return number


def parse_args(argv: Sequence[str] | None) -> Options:
    parser = argparse.ArgumentParser(
        prog="python -m app.scripts.analyze_pending",
        description="Bekleyen yorumları popüler filmlerden başlayarak toplu analiz eder.",
    )
    parser.add_argument(
        "--limit", type=positive_int, default=200, help="bir çalıştırmada en fazla yorum"
    )
    parser.add_argument(
        "--batch-size", type=positive_int, default=20, help="tek istekteki yorum sayısı"
    )
    parser.add_argument("--movie-id", type=int, help="yalnızca bu filmin yorumları")
    parser.add_argument(
        "--retry-failed", action="store_true", help="failed yorumları da yeniden dene"
    )
    parser.add_argument("--dry-run", action="store_true", help="Gemini'yi çağırmadan seçimi göster")
    parser.add_argument(
        "--sleep", type=non_negative_float, default=4.0, help="batch'ler arası bekleme (sn)"
    )
    args = parser.parse_args(argv)
    return Options(
        limit=args.limit,
        batch_size=args.batch_size,
        movie_id=args.movie_id,
        retry_failed=args.retry_failed,
        dry_run=args.dry_run,
        sleep=args.sleep,
    )


def main(argv: Sequence[str] | None = None) -> int:
    options = parse_args(argv)
    provider = build_sentiment_provider(get_settings())
    if isinstance(provider, UnavailableProvider) and not options.dry_run:
        print(
            f"Hata: {provider.reason}; yorumlar failed yapılmasın diye çalıştırılmadı.",
            file=sys.stderr,
        )
        return 1
    summary = run(options, provider, SessionLocal)
    return 2 if summary.rate_limited else 0


if __name__ == "__main__":
    sys.exit(main())
