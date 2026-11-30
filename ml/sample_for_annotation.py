"""Manuel etiketleme için tabakalı örneklem üretir (ara rapor 5.5).

Kullanım (ml/ klasöründe): python -m sample_for_annotation [--per-bucket 100]
    [--max-per-movie 3] [--b-size 100] [--random-state 42] [--data-dir data]
    [--database-url URL] [--force]

DB'den YALNIZCA okur (salt okunur transaction). Çıktılar (rating ve Gemini etiketi yok):
- data/annotation_A.xlsx: örneklemin tamamı (300 yorum).
- data/annotation_B.xlsx: bu 300'den rating grubuna göre tabakalı 100 yorum, farklı sırada;
  iki etiketleyici uyumu (kappa) bu ortak 100 üzerinden ölçülür.
- data/heldout_movies.json: örneklemdeki filmler; bu filmlerin hiçbir yorumu eğitimde
  kullanılmaz.
- data/sample_300_key.csv: id -> movie_id, rating, in_B (analiz için; etiketleyicilere
  verilmez).
"""

import argparse
import csv
import json
import os
import random
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text

from annotation_io import DATA_DIR, ML_DIR, AnnotationRow, write_annotation_workbook

RANDOM_STATE = 42
PER_BUCKET = 100
B_SIZE = 100
MAX_PER_MOVIE = 3
BUCKETS = ("1-2", "3", "4-5")
BACKEND_ENV = ML_DIR.parent / "backend" / ".env"


@dataclass(frozen=True)
class Review:
    id: int
    movie_id: int
    rating: int
    text: str


def rating_bucket(rating: int) -> str:
    if rating <= 2:
        return "1-2"
    if rating == 3:
        return "3"
    return "4-5"


def stratified_sample(
    reviews: Sequence[Review],
    per_bucket: int = PER_BUCKET,
    max_per_movie: int = MAX_PER_MOVIE,
    random_state: int = RANDOM_STATE,
) -> list[Review]:
    """Her rating grubundan `per_bucket` yorum, film başına en fazla `max_per_movie`.

    Girdi id'ye göre sıralanıp sabit tohumla karıştırılır; sonuç girdi sırasından bağımsızdır.
    """
    ordered = sorted(reviews, key=lambda r: r.id)
    random.Random(random_state).shuffle(ordered)
    per_bucket_count: Counter[str] = Counter()
    per_movie_count: Counter[int] = Counter()
    selected = []
    for review in ordered:
        bucket = rating_bucket(review.rating)
        if (
            per_bucket_count[bucket] >= per_bucket
            or per_movie_count[review.movie_id] >= max_per_movie
        ):
            continue
        selected.append(review)
        per_bucket_count[bucket] += 1
        per_movie_count[review.movie_id] += 1
    short = [b for b in BUCKETS if per_bucket_count[b] < per_bucket]
    if short:
        found = ", ".join(f"{b}: {per_bucket_count[b]}" for b in short)
        raise ValueError(f"Yeterli yorum yok ({found}; grup başına {per_bucket} gerekli)")
    return sorted(selected, key=lambda r: r.id)


def stratified_subset(
    sample: Sequence[Review], size: int = B_SIZE, random_state: int = RANDOM_STATE
) -> list[Review]:
    """Örneklemden rating grubuna göre dengeli `size` yorum (100 → 34 / 33 / 33).

    Artan yorumlar BUCKETS sırasıyla ilk gruplara verilir; sonuç girdi sırasından bağımsızdır.
    """
    quotas = {b: size // len(BUCKETS) + (i < size % len(BUCKETS)) for i, b in enumerate(BUCKETS)}
    ordered = sorted(sample, key=lambda r: r.id)
    random.Random(random_state).shuffle(ordered)
    selected = []
    for bucket in BUCKETS:
        members = [r for r in ordered if rating_bucket(r.rating) == bucket]
        if len(members) < quotas[bucket]:
            raise ValueError(
                f"{bucket} grubunda {len(members)} yorum var, alt örneklem için "
                f"{quotas[bucket]} gerekli"
            )
        selected.extend(members[: quotas[bucket]])
    return sorted(selected, key=lambda r: r.id)


def shuffled(sample: Sequence[Review], seed: int) -> list[Review]:
    result = list(sample)
    random.Random(seed).shuffle(result)
    return result


def write_outputs(
    sample: Sequence[Review], data_dir: Path, random_state: int, b_size: int = B_SIZE
) -> list[Review]:
    """Dosyaları yazar; B'ye giden alt örneklemi döndürür."""
    data_dir.mkdir(parents=True, exist_ok=True)
    subset = stratified_subset(sample, b_size, random_state)
    for suffix, reviews, seed in (
        ("A", sample, random_state + 1),
        ("B", subset, random_state + 2),
    ):
        write_annotation_workbook(
            data_dir / f"annotation_{suffix}.xlsx",
            [AnnotationRow(r.id, r.text) for r in shuffled(reviews, seed)],
        )

    heldout = {
        "description": (
            "Manuel etiketleme örneklemindeki filmler. Bu filmlerin HİÇBİR yorumu "
            "eğitim/doğrulama verisinde kullanılmaz (film düzeyinde sızıntıyı önler)."
        ),
        "random_state": random_state,
        "n_reviews": len(sample),
        "n_reviews_b": len(subset),
        "movie_ids": sorted({r.movie_id for r in sample}),
    }
    with open(data_dir / "heldout_movies.json", "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(heldout, ensure_ascii=False, indent=2) + "\n")

    with open(data_dir / "sample_300_key.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id", "movie_id", "rating", "rating_bucket", "in_B"])
        in_b = {r.id for r in subset}
        for r in sample:
            writer.writerow(
                [r.id, r.movie_id, r.rating, rating_bucket(r.rating), int(r.id in in_b)]
            )
    return subset


def resolve_database_url(explicit: str | None) -> str:
    url = (
        explicit or os.environ.get("DATABASE_URL") or dotenv_values(BACKEND_ENV).get("DATABASE_URL")
    )
    if not url:
        raise SystemExit(
            "DATABASE_URL bulunamadı (--database-url, ortam değişkeni ya da backend/.env)"
        )
    return url


def load_reviews(database_url: str) -> list[Review]:
    engine = create_engine(database_url).execution_options(postgresql_readonly=True)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT id, movie_id, rating, review_text FROM reviews "
                    "WHERE review_text IS NOT NULL ORDER BY id"
                )
            ).all()
    finally:
        engine.dispose()
    return [Review(*row) for row in rows]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sample_for_annotation")
    parser.add_argument("--per-bucket", type=int, default=PER_BUCKET)
    parser.add_argument("--max-per-movie", type=int, default=MAX_PER_MOVIE)
    parser.add_argument("--b-size", type=int, default=B_SIZE, help="B dosyasındaki yorum")
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--database-url")
    parser.add_argument(
        "--force",
        action="store_true",
        help="var olan (doldurulmuş olabilir) dosyaların üzerine yaz",
    )
    args = parser.parse_args(argv)

    existing = [
        p
        for p in (args.data_dir / "annotation_A.xlsx", args.data_dir / "annotation_B.xlsx")
        if p.exists()
    ]
    if existing and not args.force:
        names = ", ".join(p.name for p in existing)
        print(f"Hata: {names} zaten var (etiket içeriyor olabilir); --force olmadan yazılmaz.")
        return 1

    reviews = load_reviews(resolve_database_url(args.database_url))
    sample = stratified_sample(reviews, args.per_bucket, args.max_per_movie, args.random_state)
    subset = write_outputs(sample, args.data_dir, args.random_state, args.b_size)

    movies = len({r.movie_id for r in sample})
    print(
        f"Metinli yorum: {len(reviews)} -> örneklem: {len(sample)} yorum, {movies} film (held-out)"
    )
    for name, part in (("A", sample), ("B", subset)):
        buckets = Counter(rating_bucket(r.rating) for r in part)
        ratings = Counter(r.rating for r in part)
        print(
            f"{name}: {len(part)} yorum | rating grubu "
            + ", ".join(f"{b}: {buckets[b]}" for b in BUCKETS)
            + " | rating "
            + ", ".join(f"{k}: {v}" for k, v in sorted(ratings.items()))
        )
    per_movie = Counter(Counter(r.movie_id for r in sample).values())
    print(
        "Film başına yorum: "
        + ", ".join(f"{k} yorum: {v} film" for k, v in sorted(per_movie.items()))
    )
    for name in (
        "annotation_A.xlsx",
        "annotation_B.xlsx",
        "heldout_movies.json",
        "sample_300_key.csv",
    ):
        print(f"  {(args.data_dir / name).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
