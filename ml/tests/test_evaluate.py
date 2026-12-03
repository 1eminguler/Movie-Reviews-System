import csv
import random

import pytest
from sklearn.metrics import f1_score, precision_recall_fscore_support

from dataset import DatasetRow, write_dataset
from evaluate import compute_metrics, main
from train_baseline import main as train_main

WORDS = {
    "positive": ["great", "wonderful", "loved", "brilliant"],
    "neutral": ["okay", "average", "fine", "mixed"],
    "negative": ["awful", "terrible", "boring", "hated"],
}


def test_metrics_on_known_example():
    y_true = ["positive", "positive", "positive", "neutral", "negative", "negative"]
    y_pred = ["positive", "positive", "neutral", "neutral", "negative", "positive"]

    m = compute_metrics(y_true, y_pred)

    assert m.n == 6
    assert m.accuracy == pytest.approx(4 / 6)
    assert m.per_class["positive"]["precision"] == pytest.approx(2 / 3)
    assert m.per_class["positive"]["recall"] == pytest.approx(2 / 3)
    assert m.per_class["neutral"]["precision"] == pytest.approx(1 / 2)
    assert m.per_class["neutral"]["recall"] == pytest.approx(1.0)
    assert m.per_class["negative"]["precision"] == pytest.approx(1.0)
    assert m.per_class["negative"]["recall"] == pytest.approx(1 / 2)
    assert all(c["f1"] == pytest.approx(2 / 3) for c in m.per_class.values())
    assert m.macro_f1 == pytest.approx(2 / 3)
    assert m.matrix["positive"] == {"positive": 2, "neutral": 1, "negative": 0}
    assert m.matrix["negative"] == {"positive": 1, "neutral": 0, "negative": 1}


def test_metrics_match_sklearn():
    rng = random.Random(0)
    labels = list(WORDS)
    y_true = [rng.choice(labels) for _ in range(300)]
    y_pred = [t if rng.random() < 0.6 else rng.choice(labels) for t in y_true]

    m = compute_metrics(y_true, y_pred)
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)

    assert m.macro_f1 == pytest.approx(f1_score(y_true, y_pred, average="macro"))
    for i, label in enumerate(labels):
        assert m.per_class[label]["precision"] == pytest.approx(p[i])
        assert m.per_class[label]["recall"] == pytest.approx(r[i])
        assert m.per_class[label]["f1"] == pytest.approx(f[i])
        assert m.per_class[label]["support"] == s[i]


def test_macro_f1_ignores_classes_absent_from_both():
    m = compute_metrics(["positive", "negative"], ["positive", "negative"])

    assert m.macro_f1 == pytest.approx(1.0)


def make_dataset(n=600, seed=0):
    rng = random.Random(seed)
    rows = []
    for i in range(1, n + 1):
        label = rng.choice(list(WORDS))
        text = " ".join(rng.choice(WORDS[label]) for _ in range(3)) + " movie"
        rating = {"positive": 5, "neutral": 3, "negative": 1}[label]
        rows.append(DatasetRow(i, i, text, rating, label, 0.9))
    return rows


@pytest.fixture
def trained(tmp_path):
    data_dir, models_dir = tmp_path / "data", tmp_path / "models"
    write_dataset(data_dir / "dataset.csv", make_dataset())
    args = ["--dataset", str(data_dir / "dataset.csv"), "--models-dir", str(models_dir)]
    assert train_main(args) == 0
    assert (models_dir / "tfidf_lr.joblib").exists()
    return data_dir, models_dir


def run_evaluate(data_dir, models_dir, output):
    return main(
        ["--data-dir", str(data_dir), "--models-dir", str(models_dir), "--output", str(output)]
    )


def test_evaluate_without_gold_does_not_crash(trained, tmp_path):
    data_dir, models_dir = trained
    output = tmp_path / "results.md"

    assert run_evaluate(data_dir, models_dir, output) == 0

    report = output.read_text(encoding="utf-8")
    assert "etiketleme bekleniyor" in report
    assert "`turkish_eval.csv` yok" in report
    assert "| Validation (Gemini etiketi = doğru) | tfidf_lr |" in report
    assert "Validation: puan etiketi vs Gemini" in report
    assert "Gemini vs gold" not in report


def test_evaluate_with_gold_and_turkish(trained, tmp_path):
    data_dir, models_dir = trained
    with open(data_dir / "gold_300.csv", "w", encoding="utf-8", newline="") as f:
        f.write("id,label,source,review_text\n")
        f.write("9001,positive,single,great loved movie\n")
        f.write("9002,negative,agreed,awful boring movie\n")
        f.write("9003,,unresolved,okay fine movie\n")
    with open(data_dir / "heldout_gemini.csv", "w", encoding="utf-8", newline="") as f:
        f.write("id,sentiment_label,sentiment_score\n9001,positive,0.9\n")
    with open(data_dir / "sample_300_key.csv", "w", encoding="utf-8", newline="") as f:
        f.write("id,movie_id,rating,rating_bucket,in_B\n9001,1,5,4-5,0\n9002,2,3,3,1\n")
    with open(data_dir / "turkish_eval.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["review_text", "label"], ["harika film", "positive"]])
    output = tmp_path / "results.md"

    assert run_evaluate(data_dir, models_dir, output) == 0

    report = output.read_text(encoding="utf-8")
    assert "etiketleme bekleniyor" not in report
    assert "| Gold 300 (manuel etiket = doğru) | tfidf_lr | 2 |" in report
    assert "1 çözülmemiş satır hariç." in report
    assert "| Gold 300 (manuel etiket = doğru) | Gemini (baseline) | 1 | 100.0% |" in report
    assert "| Gold 300 (manuel etiket = doğru) | puan etiketi (baseline) | 2 | 50.0% |" in report
    assert "| Gemini vs gold | 1 | 100.0% |" in report
    assert "| Puan etiketi vs gold | 2 | 50.0% |" in report
    assert "| Türkçe değerlendirme | tfidf_lr | 1 |" in report


def test_evaluate_without_dataset_or_model_fails_cleanly(tmp_path):
    assert run_evaluate(tmp_path, tmp_path, tmp_path / "r.md") == 1
    write_dataset(tmp_path / "dataset.csv", make_dataset(20))
    assert run_evaluate(tmp_path, tmp_path, tmp_path / "r.md") == 1
