"""Bekleyen yorumları toplu duygu analizinden geçirir (PLAN.md Faz 5.4).

Kullanım: python -m app.scripts.analyze_pending [--limit 200] [--batch-size 10]
          [--movie-id ID] [--retry-failed] [--dry-run] [--sleep SN]

Sağlayıcı SENTIMENT_PROVIDER ayarından gelir (gemini | local_xlmr | local_tfidf); yedekler
SENTIMENT_FALLBACK_PROVIDERS ile (429/geçici hatada sıradaki denenir). --sleep
varsayılanı Gemini'de 4 sn (kota), yerel modelde 0'dır. Yerel model yüklenemezse hiçbir yorum
işlenmeden çıkılır (kod 1).

Geçici hatalar (5xx, timeout, ağ) üstel beklemeyle yeniden denenir; tükenirse batch
pending kalır. Kalıcı hatalar (geçersiz yanıt, 4xx) yalnızca o batch'i failed yapar.

Çıkış kodu: 0 = tamamlandı, 1 = yapılandırma hatası, 2 = Gemini kotası doldu (429),
3 = üst üste geçici hatalar (servis kötü durumda), 130 = Ctrl+C.
İlerleme ayrıca tutulmaz: kaldığı yeri `sentiment_status = 'pending'` gösterir.
"""

import argparse
import dataclasses
import random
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
    FallbackProvider,
    LocalProvider,
    SentimentError,
    SentimentProvider,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
    UnavailableProvider,
    build_sentiment_provider,
    describe_provider_chain,
)

# Geçici hatada bekleme süreleri (sn), her biri ±%20 jitter'lı; sayısı = en fazla yeniden deneme.
RETRY_DELAYS = (5.0, 15.0, 45.0)
RETRY_JITTER = 0.2
GEMINI_SLEEP_SECONDS = 4.0
# Bu kadar batch üst üste geçici hatayla biterse servis kötü durumda sayılır, çalıştırma durur.
MAX_TRANSIENT_STREAK = 3


@dataclass(frozen=True)
class Options:
    limit: int = 200
    batch_size: int = 10
    movie_id: int | None = None
    retry_failed: bool = False
    dry_run: bool = False
    sleep: float = GEMINI_SLEEP_SECONDS


@dataclass
class Summary:
    processed: int = 0
    done: int = 0
    failed: int = 0
    left_pending: int = 0
    transient_errors: int = 0
    retries: int = 0
    remaining_pending: int = 0
    elapsed: float = 0.0
    rate_limited: bool = False
    service_unavailable: bool = False
    interrupted: bool = False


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
        "Duygu modeli çağrılmadı, DB'ye yazılmadı."
    )
    for (movie_id, title), n in per_movie.most_common(10):
        print(f"  film {movie_id} ({title}): {n} yorum")


def print_summary(summary: Summary) -> None:
    if summary.rate_limited:
        print(
            "Gemini kotası doldu (429): durduruldu, hiçbir yorum failed yapılmadı. "
            "Sonraki çalıştırma kaldığı yerden devam eder."
        )
    if summary.service_unavailable:
        print(
            f"Üst üste {MAX_TRANSIENT_STREAK} batch geçici hatayla bitti: servis kötü durumda, "
            "durduruldu. Yorumlar pending kaldı; sonraki çalıştırma kaldığı yerden devam eder."
        )
    if summary.interrupted:
        print("Ctrl+C: durduruldu; o anki batch yazılmadı, yorumları pending kaldı.")
    print(
        f"İşlenen: {summary.processed} | done: {summary.done} | failed: {summary.failed} | "
        f"pending kaldı (yanıtsız/metni değişti/geçici hata): {summary.left_pending} | "
        f"geçici hata: {summary.transient_errors} | yeniden deneme: {summary.retries} | "
        f"Kalan pending: {summary.remaining_pending} | Süre: {summary.elapsed:.1f} sn"
    )


def analyze_with_retry(
    provider: SentimentProvider,
    batch: Sequence[Candidate],
    label: str,
    summary: Summary,
    sleep: Callable[[float], None],
) -> dict[int, SentimentResult] | None:
    """Sonuçları döndürür; kalıcı hatada None (batch failed yazılır).

    Geçici hata RETRY_DELAYS kadar yeniden denenir, tükenirse SentimentTransientError;
    429 yeniden denenmeden SentimentRateLimitError olarak yukarı iletilir.
    """
    items = [(c.id, c.text) for c in batch]
    attempt = 0
    while True:
        try:
            return provider.analyze_batch(items)
        except SentimentRateLimitError:
            raise
        except SentimentTransientError as exc:
            summary.transient_errors += 1
            if attempt == len(RETRY_DELAYS):
                raise
            delay = RETRY_DELAYS[attempt] * random.uniform(1 - RETRY_JITTER, 1 + RETRY_JITTER)
            attempt += 1
            summary.retries += 1
            print(
                f"{label} geçici hata: {exc}; {delay:.1f} sn sonra yeniden denenecek "
                f"({attempt}/{len(RETRY_DELAYS)})"
            )
            sleep(delay)
        except SentimentError as exc:
            print(f"{label} kalıcı hata: {exc}; batch failed yazılıyor")
            return None


def process_batches(
    batches: list[list[Candidate]],
    options: Options,
    provider: SentimentProvider,
    session_factory: SessionFactory,
    summary: Summary,
    sleep: Callable[[float], None],
) -> None:
    transient_streak = 0
    for index, batch in enumerate(batches, start=1):
        label = f"[batch {index}/{len(batches)}]"
        if index > 1 and options.sleep > 0:
            sleep(options.sleep)
        try:
            results = analyze_with_retry(provider, batch, label, summary, sleep)
        except SentimentRateLimitError:
            summary.rate_limited = True
            return
        except SentimentTransientError as exc:
            summary.processed += len(batch)
            summary.left_pending += len(batch)
            transient_streak += 1
            print(
                f"{label} {len(batch)} yorum: {len(RETRY_DELAYS)} yeniden denemeden sonra "
                f"hâlâ geçici hata ({exc}); bu batch'te pending kalan: {len(batch)}"
            )
            if transient_streak >= MAX_TRANSIENT_STREAK:
                summary.service_unavailable = True
                return
            continue

        transient_streak = 0
        done, failed = write_results(session_factory, batch, results)
        left = len(batch) - done - failed
        summary.processed += len(batch)
        summary.done += done
        summary.failed += failed
        summary.left_pending += left
        print(
            f"{label} {len(batch)} yorum: {done} done, {failed} failed, "
            f"bu batch'te pending kalan: {left}"
        )


def run(
    options: Options,
    provider: SentimentProvider,
    session_factory: SessionFactory,
    sleep: Callable[[float], None] | None = None,
) -> Summary:
    sleep = sleep or time.sleep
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
        try:
            process_batches(batches, options, provider, session_factory, summary, sleep)
        except KeyboardInterrupt:
            # Yarıda kalan batch'in yazımı commit edilmez; yorumları pending kalır.
            summary.interrupted = True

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


def parse_args(argv: Sequence[str] | None) -> tuple[Options, bool]:
    """(seçenekler, --sleep verildi mi); verilmediyse sağlayıcıya göre main() belirler."""
    parser = argparse.ArgumentParser(
        prog="python -m app.scripts.analyze_pending",
        description="Bekleyen yorumları popüler filmlerden başlayarak toplu analiz eder.",
    )
    parser.add_argument(
        "--limit", type=positive_int, default=200, help="bir çalıştırmada en fazla yorum"
    )
    parser.add_argument(
        "--batch-size", type=positive_int, default=10, help="tek istekteki yorum sayısı"
    )
    parser.add_argument("--movie-id", type=int, help="yalnızca bu filmin yorumları")
    parser.add_argument(
        "--retry-failed", action="store_true", help="failed yorumları da yeniden dene"
    )
    parser.add_argument("--dry-run", action="store_true", help="modeli çağırmadan seçimi göster")
    parser.add_argument(
        "--sleep",
        type=non_negative_float,
        help="batch'ler arası bekleme (sn); varsayılan Gemini'de 4, yerel modelde 0",
    )
    args = parser.parse_args(argv)
    options = Options(
        limit=args.limit,
        batch_size=args.batch_size,
        movie_id=args.movie_id,
        retry_failed=args.retry_failed,
        dry_run=args.dry_run,
        sleep=GEMINI_SLEEP_SECONDS if args.sleep is None else args.sleep,
    )
    return options, args.sleep is not None


def main(argv: Sequence[str] | None = None) -> int:
    options, sleep_given = parse_args(argv)
    settings = get_settings()
    provider = build_sentiment_provider(settings)
    print(f"Duygu sağlayıcısı: {describe_provider_chain(provider, settings)}")
    # Yedek zincirde de karar birincile göre verilir: birincil sessizce değişmez.
    primary = provider.primary[1] if isinstance(provider, FallbackProvider) else provider
    if isinstance(primary, LocalProvider):
        if not sleep_given:
            options = dataclasses.replace(options, sleep=0.0)
        if not options.dry_run:
            try:
                primary.load()
            except SentimentError as exc:
                print(
                    f"Hata: {exc}; yorumlar failed yapılmasın diye çalıştırılmadı.",
                    file=sys.stderr,
                )
                return 1
    if isinstance(primary, UnavailableProvider) and not options.dry_run:
        print(
            f"Hata: {primary.reason}; yorumlar failed yapılmasın diye çalıştırılmadı.",
            file=sys.stderr,
        )
        return 1
    try:
        summary = run(options, provider, SessionLocal)
    except KeyboardInterrupt:
        print("Ctrl+C: durduruldu.")
        return 130
    if summary.interrupted:
        return 130
    if summary.rate_limited:
        return 2
    if summary.service_unavailable:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
