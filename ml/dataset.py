"""Eğitim veri seti (data/dataset.csv) okuma ve film bazında gruplu train/validation bölmesi."""

import csv
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_io import DATA_DIR
from split import RANDOM_STATE, VALIDATION_PERCENT, is_validation_movie, rating_label

DATASET_CSV = DATA_DIR / "dataset.csv"
DATASET_META = DATA_DIR / "dataset_meta.json"
HELDOUT_GEMINI_CSV = DATA_DIR / "heldout_gemini.csv"
HELDOUT_JSON = DATA_DIR / "heldout_movies.json"
DATASET_COLUMNS = (
    "id",
    "movie_id",
    "review_text",
    "rating",
    "sentiment_label",
    "sentiment_score",
)


@dataclass(frozen=True)
class DatasetRow:
    id: int
    movie_id: int
    review_text: str
    rating: int
    sentiment_label: str
    sentiment_score: float


def read_dataset(path: Path = DATASET_CSV) -> list[DatasetRow]:
    with open(path, encoding="utf-8", newline="") as f:
        return [
            DatasetRow(
                id=int(row["id"]),
                movie_id=int(row["movie_id"]),
                review_text=row["review_text"],
                rating=int(row["rating"]),
                sentiment_label=row["sentiment_label"],
                sentiment_score=float(row["sentiment_score"]),
            )
            for row in csv.DictReader(f)
        ]


def write_dataset(path: Path, rows: Iterable[DatasetRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(DATASET_COLUMNS)
        for r in rows:
            writer.writerow(
                [r.id, r.movie_id, r.review_text, r.rating, r.sentiment_label, r.sentiment_score]
            )


def read_heldout_movie_ids(path: Path = HELDOUT_JSON) -> set[int]:
    return set(json.loads(path.read_text(encoding="utf-8"))["movie_ids"])


def read_meta(path: Path = DATASET_META) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def split_by_movie(
    rows: Sequence[DatasetRow],
    random_state: int = RANDOM_STATE,
    validation_percent: int = VALIDATION_PERCENT,
) -> tuple[list[DatasetRow], list[DatasetRow]]:
    """Film bazında gruplu bölme (~%90 / %10 film): bir filmin tüm yorumları aynı taraftadır."""
    train, validation = [], []
    for row in sorted(rows, key=lambda r: r.id):
        if is_validation_movie(row.movie_id, random_state, validation_percent):
            validation.append(row)
        else:
            train.append(row)
    return train, validation


__all__ = [
    "DATASET_COLUMNS",
    "RANDOM_STATE",
    "VALIDATION_PERCENT",
    "DatasetRow",
    "is_validation_movie",
    "rating_label",
    "read_dataset",
    "read_heldout_movie_ids",
    "read_meta",
    "split_by_movie",
    "write_dataset",
]
