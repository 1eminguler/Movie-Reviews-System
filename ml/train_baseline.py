"""TF-IDF + Logistic Regression baseline (ara rapor 5.5).

Kullanım (ml/ klasöründe): python -m train_baseline [--dataset data/dataset.csv]
    [--models-dir models] [--random-state 42]

data/dataset.csv'yi film bazında ~%90/%10 böler, yalnızca train kısmıyla eğitir (etiket =
Gemini'nin sentiment_label'ı). Model: models/tfidf_lr.joblib (repoya eklenmez).
"""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from annotation_io import LABELS, ML_DIR
from dataset import DATASET_CSV, RANDOM_STATE, DatasetRow, read_dataset, split_by_movie

MODELS_DIR = ML_DIR / "models"
MODEL_FILE = "tfidf_lr.joblib"


def build_pipeline(random_state: int = RANDOM_STATE, min_df: int = 2) -> Pipeline:
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=min_df)),
            (
                "clf",
                LogisticRegression(
                    class_weight="balanced", max_iter=2000, random_state=random_state
                ),
            ),
        ]
    )


def train(
    rows: Sequence[DatasetRow], random_state: int = RANDOM_STATE, min_df: int = 2
) -> tuple[Pipeline, list[DatasetRow], list[DatasetRow]]:
    train_rows, validation_rows = split_by_movie(rows, random_state)
    pipeline = build_pipeline(random_state, min_df)
    pipeline.fit([r.review_text for r in train_rows], [r.sentiment_label for r in train_rows])
    return pipeline, train_rows, validation_rows


def save_model(path: Path, pipeline: Pipeline, train_rows: Sequence[DatasetRow], **info) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": pipeline,
            "trained_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "n_train": len(train_rows),
            **info,
        },
        path,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=DATASET_CSV)
    parser.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(argv)

    if not args.dataset.exists():
        print(f"{args.dataset} yok; önce: python -m export_dataset")
        return 1
    rows = read_dataset(args.dataset)
    pipeline, train_rows, validation_rows = train(rows, args.random_state)
    path = args.models_dir / MODEL_FILE
    save_model(path, pipeline, train_rows, random_state=args.random_state)

    counts = Counter(r.sentiment_label for r in train_rows)
    print(
        f"Train: {len(train_rows)} yorum, {len({r.movie_id for r in train_rows})} film | "
        f"Validation: {len(validation_rows)} yorum, "
        f"{len({r.movie_id for r in validation_rows})} film"
    )
    print("Train sınıfları: " + ", ".join(f"{k}: {counts[k]}" for k in LABELS))
    print(f"Özellik sayısı: {len(pipeline.named_steps['tfidf'].vocabulary_)}")
    print(f"Model: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
