"""Yerel duygu modellerinin ortak değerlendirmesi (ara rapor 5.5).

Kullanım (ml/ klasöründe): python -m evaluate [--model tfidf_lr xlmr ...] [--data-dir data]
    [--models-dir models] [--output results.md]

Modeller: tfidf_lr (models/tfidf_lr.joblib) ve xlmr (models/xlmr/ klasörü; Colab'da eğitilip
indirilen zip; CPU'da çalışır, torch + transformers gerekir: requirements-xlmr.txt). --model
verilmezse dosyası olan tüm modeller değerlendirilir.

Test setleri (her model için):
  a) validation: dataset.csv'nin film bazında ayrılan %10'u; Gemini etiketi doğru kabul edilir
  b) data/gold_300.csv: manuel gold etiketler (yoksa "etiketleme bekleniyor")
  c) data/turkish_eval.csv: review_text, label sütunları (yoksa atlanır)
Metrikler: accuracy, macro-F1, sınıf bazında precision/recall/F1, karışıklık matrisi, yorum başına
CPU tahmin süresi. Özet tabloda modellerin yanında baseline'lar: puandan türetilen etiket ve (gold
setinde) Gemini. Ek karşılaştırma: gold varsa Gemini vs gold ve puan etiketi vs gold; yoksa
validation'da puan etiketi vs Gemini (uyum + Cohen's kappa).
Sonuç results.md'ye yazılır (her çalıştırmada baştan).
"""

import argparse
import csv
import json
import platform
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

import joblib

from agreement import cohen_kappa
from annotation_io import DATA_DIR, LABELS, ML_DIR
from dataset import (
    RANDOM_STATE,
    rating_label,
    read_dataset,
    read_meta,
    split_by_movie,
)
from xlmr_text import ID2LABEL, MAX_LENGTH, encode_head_tail

MODELS_DIR = ML_DIR / "models"
RESULTS_MD = ML_DIR / "results.md"
SINGLE_TIMING_SAMPLES = 200


class Model(Protocol):
    def predict(self, texts: Sequence[str]) -> Sequence[str]: ...


@dataclass
class LoadedModel:
    name: str
    model: Model
    info: dict


def load_joblib(path: Path) -> tuple[Model, dict]:
    bundle = joblib.load(path)
    info = {k: v for k, v in bundle.items() if k != "model"}
    return bundle["model"], info


def read_training_info(path: Path) -> dict:
    info_file = path / "training_info.json"
    return json.loads(info_file.read_text(encoding="utf-8")) if info_file.exists() else {}


class XlmrModel:
    """models/xlmr/ klasöründeki ince ayarlı XLM-R; CPU'da, eğitimdeki baş+son kodlamayla."""

    def __init__(self, path: Path, batch_size: int = 16):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to("cpu").eval()
        label_map = path / "label_map.json"
        id2label = (
            json.loads(label_map.read_text(encoding="utf-8"))["id2label"]
            if label_map.exists()
            else ID2LABEL
        )
        self.id2label = {int(k): v for k, v in id2label.items()}
        self.max_length = read_training_info(path).get("max_length", MAX_LENGTH)
        self.batch_size = batch_size

    def predict(self, texts: Sequence[str]) -> list[str]:
        predictions = []
        for start in range(0, len(texts), self.batch_size):
            ids = [
                encode_head_tail(self.tokenizer, t, self.max_length)
                for t in texts[start : start + self.batch_size]
            ]
            batch = self.tokenizer.pad({"input_ids": ids}, return_tensors="pt")
            with self.torch.inference_mode():
                logits = self.model(**batch).logits
            predictions += [self.id2label[i] for i in logits.argmax(-1).tolist()]
        return predictions


def load_xlmr(path: Path) -> tuple[Model, dict]:
    return XlmrModel(path), read_training_info(path)


@dataclass(frozen=True)
class ModelSpec:
    filename: str
    loader: Callable[[Path], tuple[Model, dict]]
    train_hint: str


# Model türü -> dosya/klasör, yükleyici, nasıl (yeniden) eğitileceği.
MODEL_REGISTRY: dict[str, ModelSpec] = {
    "tfidf_lr": ModelSpec("tfidf_lr.joblib", load_joblib, "`python -m train_baseline`"),
    "xlmr": ModelSpec("xlmr", load_xlmr, "Colab'da `train_xlmr.ipynb`"),
}


@dataclass
class Metrics:
    n: int
    accuracy: float
    macro_f1: float
    per_class: dict[str, dict[str, float]]
    matrix: dict[str, dict[str, int]]


def compute_metrics(
    y_true: Sequence[str], y_pred: Sequence[str], labels: Sequence[str] = LABELS
) -> Metrics:
    """Macro-F1, gerçek ya da tahminde en az bir kez geçen sınıfların F1 ortalamasıdır."""
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("y_true ve y_pred aynı uzunlukta ve boş olmamalı")
    matrix = {t: dict.fromkeys(labels, 0) for t in labels}
    for t, p in zip(y_true, y_pred, strict=True):
        matrix[t][p] += 1
    per_class = {}
    for label in labels:
        tp = matrix[label][label]
        predicted = sum(matrix[t][label] for t in labels)
        support = sum(matrix[label].values())
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": support,
            "predicted": predicted,
        }
    present = [k for k, v in per_class.items() if v["support"] or v["predicted"]]
    return Metrics(
        n=len(y_true),
        accuracy=sum(t == p for t, p in zip(y_true, y_pred, strict=True)) / len(y_true),
        macro_f1=sum(per_class[k]["f1"] for k in present) / len(present),
        per_class=per_class,
        matrix=matrix,
    )


@dataclass
class EvalSet:
    key: str
    title: str
    texts: list[str]
    labels: list[str]
    note: str = ""
    # Baseline adı -> satır başına etiket (yoksa None; o satır baseline metriğine girmez).
    baselines: dict[str, list[str | None]] = field(default_factory=dict)


@dataclass
class Timing:
    batch_ms: float
    single_ms: float


def measure(model: Model, texts: Sequence[str]) -> tuple[list[str], Timing]:
    start = time.perf_counter()
    predictions = list(model.predict(texts))
    batch_ms = (time.perf_counter() - start) * 1000 / len(texts)
    singles = []
    for text in texts[:SINGLE_TIMING_SAMPLES]:
        start = time.perf_counter()
        model.predict([text])
        singles.append((time.perf_counter() - start) * 1000)
    return predictions, Timing(batch_ms, statistics.median(singles))


def read_labeled_csv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_gold(path: Path) -> tuple[list[dict[str, str]], int]:
    """(etiketli satırlar, çözülmemiş satır sayısı)."""
    rows = read_labeled_csv(path)
    labeled = [r for r in rows if (r.get("label") or "").strip() in LABELS]
    return labeled, len(rows) - len(labeled)


def read_id_column(path: Path, column: str) -> dict[int, str]:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {int(r["id"]): r[column] for r in csv.DictReader(f)}


def pct(x: float) -> str:
    return f"{x:.1%}"


def f3(x: float) -> str:
    return f"{x:.3f}"


def metrics_tables(metrics: Metrics, truth_name: str = "gerçek") -> list[str]:
    lines = [
        "| Sınıf | Precision | Recall | F1 | Destek |",
        "| --- | --- | --- | --- | --- |",
    ]
    for label in LABELS:
        c = metrics.per_class[label]
        lines.append(
            f"| {label} | {f3(c['precision'])} | {f3(c['recall'])} | {f3(c['f1'])} "
            f"| {c['support']} |"
        )
    lines += [
        "",
        f"Karışıklık matrisi (satır = {truth_name}, sütun = tahmin):",
        "",
        f"| {truth_name} \\ tahmin | " + " | ".join(LABELS) + " |",
        "| --- |" + " --- |" * len(LABELS),
    ]
    for t in LABELS:
        lines.append(f"| {t} | " + " | ".join(str(metrics.matrix[t][p]) for p in LABELS) + " |")
    return lines


def baseline_metrics(eval_set: EvalSet, name: str) -> Metrics | None:
    pairs = [(t, p) for t, p in zip(eval_set.labels, eval_set.baselines[name], strict=True) if p]
    if not pairs:
        return None
    truth, predicted = zip(*pairs, strict=True)
    return compute_metrics(truth, predicted)


def comparison_row(name: str, truth: Sequence[str], other: Sequence[str]) -> str:
    m = compute_metrics(truth, other)
    return (
        f"| {name} | {m.n} | {pct(m.accuracy)} | {f3(m.macro_f1)} "
        f"| {f3(cohen_kappa(truth, other))} |"
    )


def evaluate(
    model_names: Sequence[str],
    data_dir: Path,
    models_dir: Path,
    random_state: int = RANDOM_STATE,
    now: datetime | None = None,
) -> str:
    dataset = read_dataset(data_dir / "dataset.csv")
    meta = read_meta(data_dir / "dataset_meta.json")
    train_rows, validation = split_by_movie(dataset, random_state)
    if not validation:
        raise SystemExit("Validation kümesi boş; dataset.csv çok küçük")

    eval_sets = [
        EvalSet(
            "validation",
            "Validation (Gemini etiketi = doğru)",
            [r.review_text for r in validation],
            [r.sentiment_label for r in validation],
            baselines={"puan etiketi": [rating_label(r.rating) for r in validation]},
        )
    ]
    gold_path = data_dir / "gold_300.csv"
    gold: list[dict[str, str]] = []
    gemini = read_id_column(data_dir / "heldout_gemini.csv", "sentiment_label")
    ratings = read_id_column(data_dir / "sample_300_key.csv", "rating")
    skipped: list[str] = []
    if gold_path.exists():
        gold, unresolved = load_gold(gold_path)
        note = f"{unresolved} çözülmemiş satır hariç." if unresolved else ""
        if gold:
            eval_sets.append(
                EvalSet(
                    "gold",
                    "Gold 300 (manuel etiket = doğru)",
                    [r["review_text"] for r in gold],
                    [r["label"] for r in gold],
                    note,
                    baselines={
                        "Gemini": [gemini.get(int(r["id"])) for r in gold],
                        "puan etiketi": [
                            rating_label(int(ratings[int(r["id"])]))
                            if int(r["id"]) in ratings
                            else None
                            for r in gold
                        ],
                    },
                )
            )
        else:
            skipped.append("Gold 300 — dosya var ama etiketli satır yok; etiketleme bekleniyor.")
    else:
        skipped.append("Gold 300 — `gold_300.csv` yok; **etiketleme bekleniyor**.")
    turkish_path = data_dir / "turkish_eval.csv"
    if turkish_path.exists():
        turkish = [
            r for r in read_labeled_csv(turkish_path) if (r.get("label") or "").strip() in LABELS
        ]
        eval_sets.append(
            EvalSet(
                "turkish",
                "Türkçe değerlendirme",
                [r["review_text"] for r in turkish],
                [r["label"].strip() for r in turkish],
            )
        )
    else:
        skipped.append("Türkçe değerlendirme — `turkish_eval.csv` yok; atlandı.")

    models = []
    for name in model_names:
        spec = MODEL_REGISTRY[name]
        model, info = spec.loader(models_dir / spec.filename)
        models.append(LoadedModel(name, model, info))

    results: dict[tuple[str, str], tuple[Metrics, Timing]] = {}
    for eval_set in eval_sets:
        for m in models:
            predictions, timing = measure(m.model, eval_set.texts)
            results[(eval_set.key, m.name)] = (
                compute_metrics(eval_set.labels, predictions),
                timing,
            )

    now = now or datetime.now().astimezone()
    turkish_n = sum(len(s.texts) for s in eval_sets if s.key == "turkish")
    status = meta.get("db_status", {})
    lines = [
        "# Yerel duygu modeli — değerlendirme sonuçları",
        "",
        "> `python -m evaluate` tarafından üretilir; her çalıştırmada baştan yazılır.",
        "",
        f"- **Çalıştırma:** {now.isoformat(timespec='seconds')} — CPU: "
        f"{platform.processor() or platform.machine()}",
        f"- **Veri tarihi (export):** {meta.get('exported_at', 'bilinmiyor')} — DB'de "
        + ", ".join(f"{k}: {v}" for k, v in status.items()),
        f"- **dataset.csv:** {len(dataset)} yorum, {len({r.movie_id for r in dataset})} film "
        f"(held-out filmlerden çıkarılan: {meta.get('n_heldout_excluded', '?')})",
        f"- **Bölme (film bazında, random_state={random_state}):** train {len(train_rows)} yorum / "
        f"{len({r.movie_id for r in train_rows})} film; validation {len(validation)} yorum / "
        f"{len({r.movie_id for r in validation})} film",
        "- **Sınıf dağılımı (dataset.csv):** "
        + ", ".join(f"{k}: {sum(r.sentiment_label == k for r in dataset)}" for k in LABELS),
        f"- **Gold:** {len(gold) or 'yok'}; **Türkçe:** {turkish_n or 'yok'}",
    ]
    for m in models:
        trained = m.info.get("trained_at", "?")
        n_train = m.info.get("n_train")
        warn = (
            f" ⚠ model güncel train kümesiyle eğitilmemiş; {MODEL_REGISTRY[m.name].train_hint} "
            "ile yeniden eğit"
            if n_train is not None and n_train != len(train_rows)
            else ""
        )
        lines.append(f"- **Model `{m.name}`:** eğitim {trained}, train {n_train}{warn}")

    lines += [
        "",
        "## Özet",
        "",
        "| Test seti | Yöntem | n | Accuracy | Macro-F1 | ms/yorum (toplu) "
        "| ms/yorum (tekil, medyan) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for eval_set in eval_sets:
        for m in models:
            metrics, timing = results[(eval_set.key, m.name)]
            lines.append(
                f"| {eval_set.title} | {m.name} | {metrics.n} | {pct(metrics.accuracy)} "
                f"| {f3(metrics.macro_f1)} | {timing.batch_ms:.3f} | {timing.single_ms:.3f} |"
            )
        for name in eval_set.baselines:
            metrics = baseline_metrics(eval_set, name)
            if metrics:
                lines.append(
                    f"| {eval_set.title} | {name} (baseline) | {metrics.n} "
                    f"| {pct(metrics.accuracy)} | {f3(metrics.macro_f1)} | — | — |"
                )
    lines += [
        "",
        "Baseline'lar model değildir: *puan etiketi* = 1-2 negative, 3 neutral, 4-5 positive; "
        "*Gemini* = Gemini'nin etiketi (yalnızca gold setinde; analizi bitmemiş yorumlar hariç). "
        "Model süreleri CPU'da ölçülür.",
    ]
    for line in skipped:
        lines.append(f"\n_{line}_")

    for eval_set in eval_sets:
        lines += ["", f"## {eval_set.title}"]
        if eval_set.note:
            lines += ["", eval_set.note]
        for m in models:
            metrics, _ = results[(eval_set.key, m.name)]
            lines += ["", f"### {m.name}", ""]
            lines += metrics_tables(metrics)
        for name in eval_set.baselines:
            metrics = baseline_metrics(eval_set, name)
            if metrics:
                lines += ["", f"### {name} (baseline)", ""]
                lines += metrics_tables(metrics)

    lines += [
        "",
        "## Ek karşılaştırmalar",
        "",
        "| Karşılaştırma | n | Uyum (accuracy) | Macro-F1 | Cohen's kappa |",
        "| --- | --- | --- | --- | --- |",
    ]
    if gold:
        with_gemini = [r for r in gold if int(r["id"]) in gemini]
        if with_gemini:
            lines.append(
                comparison_row(
                    "Gemini vs gold",
                    [r["label"] for r in with_gemini],
                    [gemini[int(r["id"])] for r in with_gemini],
                )
            )
        with_rating = [r for r in gold if int(r["id"]) in ratings]
        if with_rating:
            lines.append(
                comparison_row(
                    "Puan etiketi vs gold",
                    [r["label"] for r in with_rating],
                    [rating_label(int(ratings[int(r["id"])])) for r in with_rating],
                )
            )
        lines += [
            "",
            f"Gemini etiketi olan gold yorum: {len(with_gemini)} / {len(gold)} "
            "(analizi bitmemiş olanlar hariç). Puan etiketi: 1-2 negative, 3 neutral, "
            "4-5 positive.",
        ]
    else:
        truth = [r.sentiment_label for r in validation]
        by_rating = [rating_label(r.rating) for r in validation]
        lines.append(comparison_row("Validation: puan etiketi vs Gemini", truth, by_rating))
        lines += [
            "",
            "Gold henüz yok; bunun yerine validation'da puandan türetilen etiket (1-2 negative, "
            "3 neutral, 4-5 positive) Gemini etiketiyle karşılaştırıldı (Gemini = satır).",
            "",
        ]
        lines += metrics_tables(compute_metrics(truth, by_rating), truth_name="Gemini")
    return "\n".join(lines) + "\n"


def available_models(models_dir: Path) -> list[str]:
    return [name for name, spec in MODEL_REGISTRY.items() if (models_dir / spec.filename).exists()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--model", "--models", dest="models", nargs="+", choices=sorted(MODEL_REGISTRY)
    )
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    parser.add_argument("--output", type=Path, default=RESULTS_MD)
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(argv)

    if not (args.data_dir / "dataset.csv").exists():
        print("dataset.csv yok; önce: python -m export_dataset")
        return 1
    names = args.models or available_models(args.models_dir)
    missing = [n for n in names if not (args.models_dir / MODEL_REGISTRY[n].filename).exists()]
    if not names or missing:
        for name in missing or MODEL_REGISTRY:
            spec = MODEL_REGISTRY[name]
            print(f"{name}: {args.models_dir / spec.filename} yok; önce {spec.train_hint}")
        return 1

    report = evaluate(names, args.data_dir, args.models_dir, args.random_state)
    with open(args.output, "w", encoding="utf-8", newline="\n") as f:
        f.write(report)
    print(report)
    print(f"Yazıldı: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
