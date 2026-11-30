"""Gemini etiketli yorumları eğitim veri setine aktarır (ara rapor 5.5).

Kullanım (ml/ klasöründe): python -m export_dataset [--data-dir data] [--database-url URL]

DB'den YALNIZCA okur. sentiment_status = 'done' yorumlar alınır; heldout_movies.json'daki
filmlerin yorumları HARİÇ tutulur. Gemini toplu analizi sürerken de çalışır; her çalıştırma
dosyaları baştan yazar (aynı DB içeriği -> aynı çıktı).

Çıktılar (repoya eklenmez, yeniden üretilebilir):
- data/dataset.csv: id, movie_id, review_text, rating, sentiment_label, sentiment_score
- data/heldout_gemini.csv: gold örneklemindeki yorumların Gemini etiketi (yalnızca
  değerlendirmede "Gemini vs gold" için; eğitimde kullanılmaz)
- data/dataset_meta.json: aktarım zamanı, satır sayıları, sınıf dağılımı
"""

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, text

from annotation_io import DATA_DIR, LABELS
from dataset import DatasetRow, read_heldout_movie_ids, write_dataset
from sample_for_annotation import resolve_database_url

DONE_QUERY = (
    "SELECT id, movie_id, review_text, rating, sentiment_label, sentiment_score "
    "FROM reviews WHERE sentiment_status = 'done' ORDER BY id"
)
STATUS_QUERY = "SELECT sentiment_status, count(*) FROM reviews GROUP BY sentiment_status"


def load_done_reviews(database_url: str) -> tuple[list[DatasetRow], dict[str, int]]:
    engine = create_engine(database_url).execution_options(postgresql_readonly=True)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text(DONE_QUERY)).all()
            status = dict(connection.execute(text(STATUS_QUERY)).all())
    finally:
        engine.dispose()
    reviews = [
        DatasetRow(
            id=r.id,
            movie_id=r.movie_id,
            review_text=r.review_text,
            rating=r.rating,
            sentiment_label=r.sentiment_label,
            sentiment_score=float(r.sentiment_score),
        )
        for r in rows
    ]
    return reviews, status


def split_heldout(
    rows: Sequence[DatasetRow], heldout_movie_ids: set[int]
) -> tuple[list[DatasetRow], list[DatasetRow]]:
    """(eğitim için kullanılabilir, held-out filmlere ait) olarak ayırır."""
    kept = [r for r in rows if r.movie_id not in heldout_movie_ids]
    excluded = [r for r in rows if r.movie_id in heldout_movie_ids]
    return kept, excluded


def read_sample_ids(path: Path) -> set[int]:
    if not path.exists():
        return set()
    with open(path, encoding="utf-8", newline="") as f:
        return {int(row["id"]) for row in csv.DictReader(f)}


def export(
    rows: Sequence[DatasetRow],
    status: dict[str, int],
    data_dir: Path,
    exported_at: datetime | None = None,
) -> dict:
    heldout_ids = read_heldout_movie_ids(data_dir / "heldout_movies.json")
    kept, excluded = split_heldout(rows, heldout_ids)
    write_dataset(data_dir / "dataset.csv", kept)

    sample_ids = read_sample_ids(data_dir / "sample_300_key.csv")
    with open(data_dir / "heldout_gemini.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id", "sentiment_label", "sentiment_score"])
        for r in excluded:
            if r.id in sample_ids:
                writer.writerow([r.id, r.sentiment_label, r.sentiment_score])

    classes = Counter(r.sentiment_label for r in kept)
    meta = {
        "exported_at": (exported_at or datetime.now().astimezone()).isoformat(timespec="seconds"),
        "db_status": dict(sorted(status.items())),
        "n_done": len(rows),
        "n_heldout_excluded": len(excluded),
        "n_rows": len(kept),
        "n_movies": len({r.movie_id for r in kept}),
        "class_counts": {label: classes[label] for label in LABELS},
    }
    with open(data_dir / "dataset_meta.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return meta


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--database-url")
    args = parser.parse_args(argv)

    rows, status = load_done_reviews(resolve_database_url(args.database_url))
    meta = export(rows, status, args.data_dir)

    print("DB durumu: " + ", ".join(f"{k}: {v}" for k, v in meta["db_status"].items()))
    print(
        f"done: {meta['n_done']} -> held-out filmlerden çıkarılan: {meta['n_heldout_excluded']}"
        f" -> dataset.csv: {meta['n_rows']} yorum, {meta['n_movies']} film"
    )
    total = meta["n_rows"] or 1
    print("Sınıf dağılımı:")
    for label, count in meta["class_counts"].items():
        print(f"  {label:<9} {count:>6}  ({count / total:.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
