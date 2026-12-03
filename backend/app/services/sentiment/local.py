"""Yerel duygu modelleri (ml/ altında eğitilen XLM-R ve TF-IDF + LR), CPU'da.

torch/transformers/joblib yalnızca model ilk kullanıldığında import edilir: bu paketler kurulu
değilse backend yine açılır, Gemini modu etkilenmez (requirements-local-model.txt).
Modeller süreç başına bir kez yüklenir ve iş parçacıkları arasında paylaşılır.
"""

import json
import math
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from app.core.enums import SentimentLabel
from app.services.sentiment.base import SentimentError, SentimentResult
from app.services.sentiment.xlmr_text import MAX_LENGTH, encode_head_tail

INSTALL_HINT = "pip install -r requirements-local-model.txt (bkz. backend/CLAUDE.md)"

# (tür, yol) -> yüklenmiş model. Yükleme başarısızsa önbelleğe girmez; sonraki çağrı yeniden dener.
_models: dict[tuple[str, Path], Any] = {}
_models_lock = threading.Lock()


def _load_once(key: tuple[str, Path], loader: Callable[[], Any]) -> Any:
    model = _models.get(key)
    if model is None:
        with _models_lock:
            model = _models.get(key)
            if model is None:
                model = loader()
                _models[key] = model
    return model


def clear_model_cache() -> None:
    with _models_lock:
        _models.clear()


def _to_label(value: object, source: str) -> SentimentLabel:
    try:
        return SentimentLabel(str(value))
    except ValueError as exc:
        raise SentimentError(f"{source}: bilinmeyen etiket {value!r}") from exc


def _softmax(row: Sequence[float]) -> list[float]:
    top = max(row)
    exps = [math.exp(x - top) for x in row]
    total = sum(exps)
    return [e / total for e in exps]


def _best(probabilities: Sequence[float], labels: Sequence[SentimentLabel]) -> SentimentResult:
    index = max(range(len(probabilities)), key=probabilities.__getitem__)
    return SentimentResult(label=labels[index], score=round(float(probabilities[index]), 2))


class XlmrModel:
    """İnce ayarlı XLM-R; eğitimdeki baş+son kodlamayla (ml/evaluate.py XlmrModel ile aynı)."""

    def __init__(
        self, torch: Any, tokenizer: Any, model: Any, labels: list[SentimentLabel], max_length: int
    ) -> None:
        self.torch = torch
        self.tokenizer = tokenizer
        self.model = model
        self.labels = labels
        self.max_length = max_length

    def predict(self, texts: Sequence[str]) -> list[SentimentResult]:
        ids = [encode_head_tail(self.tokenizer, text, self.max_length) for text in texts]
        batch = self.tokenizer.pad({"input_ids": ids}, return_tensors="pt")
        with self.torch.inference_mode():
            logits = self.model(**batch).logits.tolist()
        return [_best(_softmax(row), self.labels) for row in logits]


def load_xlmr(path: Path) -> XlmrModel:
    if not (path / "config.json").is_file():
        raise SentimentError(
            f"XLM-R modeli bulunamadı: {path} (LOCAL_XLMR_MODEL_DIR; Colab'dan indirilen "
            "xlmr.zip bu klasöre açılmalı)"
        )
    label_map = path / "label_map.json"
    if not label_map.is_file():
        raise SentimentError(f"XLM-R etiket eşlemesi bulunamadı: {label_map}")
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
    except ImportError as exc:
        raise SentimentError(
            f"Yerel XLM-R için torch + transformers gerekli: {INSTALL_HINT}"
        ) from exc

    try:
        id2label = json.loads(label_map.read_text(encoding="utf-8"))["id2label"]
        ids = sorted(int(i) for i in id2label)
    except (ValueError, KeyError, TypeError) as exc:
        raise SentimentError(f"Geçersiz etiket eşlemesi: {label_map}") from exc
    if ids != list(range(len(ids))):
        raise SentimentError(f"Etiket id'leri 0..n-1 olmalı: {label_map}")
    labels = [_to_label(id2label[str(i)], label_map.name) for i in ids]

    info_file = path / "training_info.json"
    info = json.loads(info_file.read_text(encoding="utf-8")) if info_file.is_file() else {}
    try:
        tokenizer = AutoTokenizer.from_pretrained(path)
        model = AutoModelForSequenceClassification.from_pretrained(path).to("cpu").eval()
    except Exception as exc:
        raise SentimentError(f"XLM-R modeli yüklenemedi ({path}): {exc}") from exc
    if model.config.num_labels != len(labels):
        raise SentimentError(
            f"Model {model.config.num_labels} sınıflı, label_map.json {len(labels)} etiketli"
        )
    return XlmrModel(torch, tokenizer, model, labels, int(info.get("max_length", MAX_LENGTH)))


class TfidfModel:
    def __init__(self, pipeline: Any, labels: list[SentimentLabel]) -> None:
        self.pipeline = pipeline
        self.labels = labels

    def predict(self, texts: Sequence[str]) -> list[SentimentResult]:
        return [_best(list(row), self.labels) for row in self.pipeline.predict_proba(list(texts))]


def load_tfidf(path: Path) -> TfidfModel:
    if not path.is_file():
        raise SentimentError(
            f"TF-IDF modeli bulunamadı: {path} (LOCAL_TFIDF_MODEL_PATH; ml/ klasöründe "
            "python -m train_baseline)"
        )
    try:
        import joblib
    except ImportError as exc:
        raise SentimentError(
            f"Yerel TF-IDF için scikit-learn + joblib gerekli: {INSTALL_HINT}"
        ) from exc
    try:
        bundle = joblib.load(path)
    except Exception as exc:
        raise SentimentError(f"TF-IDF modeli yüklenemedi ({path}): {exc}") from exc
    pipeline = bundle["model"] if isinstance(bundle, dict) else bundle
    if not hasattr(pipeline, "predict_proba") or not hasattr(pipeline, "classes_"):
        raise SentimentError(f"TF-IDF dosyası olasılık veren eğitilmiş bir model değil: {path}")
    return TfidfModel(pipeline, [_to_label(c, path.name) for c in pipeline.classes_])


class LocalProvider:
    """Ortak akış: modeli bir kez yükle, metinleri sırayla parçalar halinde tahmin et."""

    kind: str
    name: str

    def __init__(self, path: Path, batch_size: int = 16) -> None:
        self.path = path
        self.batch_size = batch_size

    def _loader(self) -> Any:
        raise NotImplementedError

    def load(self) -> Any:
        """Modeli yükler (zaten yüklüyse önbellekten); yüklenemezse SentimentError."""
        return _load_once((self.kind, self.path), self._loader)

    def _predict(self, texts: list[str]) -> list[SentimentResult]:
        model = self.load()
        results: list[SentimentResult] = []
        try:
            for start in range(0, len(texts), self.batch_size):
                results += model.predict(texts[start : start + self.batch_size])
        except SentimentError:
            raise
        except Exception as exc:
            raise SentimentError(f"{self.name} tahmini başarısız: {exc}") from exc
        if len(results) != len(texts):
            raise SentimentError(f"{self.name} {len(texts)} metin için {len(results)} sonuç verdi")
        return results

    def analyze(self, text: str) -> SentimentResult:
        return self._predict([text])[0]

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        if not items:
            return {}
        results = self._predict([text for _, text in items])
        return {review_id: result for (review_id, _), result in zip(items, results, strict=True)}


class LocalXlmrProvider(LocalProvider):
    kind = "xlmr"
    name = "Yerel XLM-R"

    def _loader(self) -> XlmrModel:
        return load_xlmr(self.path)


class LocalTfidfProvider(LocalProvider):
    kind = "tfidf"
    name = "Yerel TF-IDF"

    def _loader(self) -> TfidfModel:
        return load_tfidf(self.path)
