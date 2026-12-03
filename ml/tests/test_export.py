import csv
import json
from datetime import datetime, timezone

from dataset import DatasetRow, read_dataset
from export_dataset import export, split_heldout

WHEN = datetime(2026, 11, 30, tzinfo=timezone.utc)


def row(review_id, movie_id, label="positive"):
    return DatasetRow(review_id, movie_id, f"review {review_id}", 4, label, 0.9)


def write_heldout(data_dir, movie_ids):
    (data_dir / "heldout_movies.json").write_text(
        json.dumps({"movie_ids": movie_ids}), encoding="utf-8"
    )


def test_split_heldout_excludes_heldout_movies():
    rows = [row(1, 10), row(2, 11), row(3, 10), row(4, 12)]

    kept, excluded = split_heldout(rows, {10})

    assert [r.id for r in kept] == [2, 4]
    assert [r.id for r in excluded] == [1, 3]


def test_export_writes_dataset_without_heldout_and_meta(tmp_path):
    write_heldout(tmp_path, [10, 12])
    with open(tmp_path / "sample_300_key.csv", "w", encoding="utf-8", newline="") as f:
        f.write("id,movie_id,rating,rating_bucket,in_B\n1,10,4,4-5,1\n")
    rows = [
        row(1, 10),
        row(2, 11, "negative"),
        row(3, 10),
        row(4, 12),
        DatasetRow(5, 13, 'multi\nline, "quoted"', 2, "neutral", 0.55),
    ]

    meta = export(rows, {"done": 5, "pending": 7}, tmp_path, WHEN)

    dataset = read_dataset(tmp_path / "dataset.csv")
    assert [r.id for r in dataset] == [2, 5]
    assert dataset[1].review_text == 'multi\nline, "quoted"'
    assert {r.movie_id for r in dataset}.isdisjoint({10, 12})
    with open(tmp_path / "heldout_gemini.csv", encoding="utf-8") as f:
        assert [r["id"] for r in csv.DictReader(f)] == ["1"]
    assert meta["n_rows"] == 2
    assert meta["n_heldout_excluded"] == 3
    assert meta["class_counts"] == {"positive": 0, "neutral": 1, "negative": 1}
    assert meta["exported_at"] == "2026-11-30T00:00:00+00:00"
    assert json.loads((tmp_path / "dataset_meta.json").read_text(encoding="utf-8")) == meta


def test_export_is_idempotent(tmp_path):
    write_heldout(tmp_path, [10])
    rows = [row(1, 10), row(2, 11)]

    export(rows, {"done": 2}, tmp_path, WHEN)
    first = (tmp_path / "dataset.csv").read_bytes()
    export(rows, {"done": 2}, tmp_path, WHEN)

    assert (tmp_path / "dataset.csv").read_bytes() == first
