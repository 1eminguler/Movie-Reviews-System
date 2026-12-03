"""Yerel sağlayıcılar: torch/transformers/joblib sys.modules üzerinden sahte modüllerle değiştirilir;
gerçek model yüklenmez (CI'da bu paketler kurulu değil)."""

import json
import math
import os
import subprocess
import sys
import threading
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, Settings
from app.core.enums import SentimentLabel
from app.services.sentiment import (
    GeminiProvider,
    LocalTfidfProvider,
    LocalXlmrProvider,
    SentimentError,
    SentimentResult,
    UnavailableProvider,
    build_sentiment_provider,
)
from app.services.sentiment.local import clear_model_cache


@pytest.fixture(autouse=True)
def fresh_model_cache():
    clear_model_cache()
    yield
    clear_model_cache()


def settings(**overrides):
    values = {"DATABASE_URL": "postgresql+psycopg://x@y/z", "SECRET_KEY": "k"}
    return Settings(_env_file=None, **{**values, **overrides})


# --- Fabrika ---------------------------------------------------------------------------


def test_default_provider_is_gemini(monkeypatch):
    monkeypatch.delenv("SENTIMENT_PROVIDER", raising=False)
    config = settings(GOOGLE_API_KEY="key")

    assert config.SENTIMENT_PROVIDER == "gemini"
    assert isinstance(build_sentiment_provider(config), GeminiProvider)
    assert isinstance(build_sentiment_provider(settings(GOOGLE_API_KEY="")), UnavailableProvider)


def test_factory_builds_local_xlmr_with_path_relative_to_backend():
    provider = build_sentiment_provider(
        settings(SENTIMENT_PROVIDER="local_xlmr", LOCAL_MODEL_BATCH_SIZE=4)
    )

    assert isinstance(provider, LocalXlmrProvider)
    assert provider.path == (BACKEND_DIR / "../ml/models/xlmr").resolve()
    assert provider.batch_size == 4


def test_factory_builds_local_tfidf_and_keeps_absolute_path(tmp_path):
    model_path = tmp_path / "m.joblib"
    provider = build_sentiment_provider(
        settings(SENTIMENT_PROVIDER="local_tfidf", LOCAL_TFIDF_MODEL_PATH=str(model_path))
    )

    assert isinstance(provider, LocalTfidfProvider)
    assert provider.path == model_path


def test_local_provider_does_not_need_api_key():
    provider = build_sentiment_provider(
        settings(SENTIMENT_PROVIDER="local_xlmr", GOOGLE_API_KEY="")
    )

    assert isinstance(provider, LocalXlmrProvider)


@pytest.mark.parametrize("value", ["local", "openai", ""])
def test_unknown_provider_is_rejected(value):
    with pytest.raises(ValidationError):
        settings(SENTIMENT_PROVIDER=value)


def test_local_batch_size_must_be_positive():
    with pytest.raises(ValidationError):
        settings(LOCAL_MODEL_BATCH_SIZE=0)


def test_app_import_does_not_import_heavy_ml_packages():
    code = (
        "import sys, app.main, app.scripts.analyze_pending; "
        "print(sorted(m for m in ('torch', 'transformers', 'joblib', 'sklearn') "
        "if m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env={**os.environ, "SENTIMENT_PROVIDER": "local_xlmr"},
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert out.strip() == "[]"


# --- XLM-R (sahte torch + transformers) ------------------------------------------------

VOCAB = {"bad": 10, "meh": 11, "good": 12}
CLS, SEP, PAD = 0, 2, 1
# label_map bilerek eğitimdekinden farklı sırada: eşleme dosyadan okunmalı.
CUSTOM_ID2LABEL = {"0": "positive", "1": "negative", "2": "neutral"}
WORD_LOGITS = {10: [0.0, 3.0, 0.0], 11: [0.0, 0.0, 1.0], 12: [2.0, 0.0, 0.0]}


class Logits(list):
    def tolist(self):
        return [list(row) for row in self]


class FakeTokenizer:
    cls_token_id = CLS
    sep_token_id = SEP

    def __init__(self):
        self.padded: list[list[list[int]]] = []

    def __call__(self, text, add_special_tokens=True):
        assert add_special_tokens is False
        return {"input_ids": [VOCAB.get(word, 99) for word in text.split()]}

    def pad(self, encoded, return_tensors=None):
        assert return_tensors == "pt"
        self.padded.append(encoded["input_ids"])
        return {"input_ids": encoded["input_ids"]}


class FakeModel:
    def __init__(self, num_labels=3):
        self.config = SimpleNamespace(num_labels=num_labels)
        self.device = None
        self.calls = 0
        self.error: Exception | None = None

    def to(self, device):
        self.device = device
        return self

    def eval(self):
        return self

    def __call__(self, input_ids):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return SimpleNamespace(
            logits=Logits(WORD_LOGITS.get(ids[1], [0.0, 0.0, 0.0]) for ids in input_ids)
        )


class FakeTransformers:
    def __init__(self, num_labels=3):
        self.tokenizer = FakeTokenizer()
        self.model = FakeModel(num_labels)
        self.loads = 0
        self.lock = threading.Lock()

    def install(self, monkeypatch):
        torch = ModuleType("torch")
        torch.inference_mode = nullcontext
        transformers = ModuleType("transformers")
        outer = self

        class AutoTokenizer:
            @staticmethod
            def from_pretrained(path):
                return outer.tokenizer

        class AutoModelForSequenceClassification:
            @staticmethod
            def from_pretrained(path):
                with outer.lock:
                    outer.loads += 1
                return outer.model

        transformers.AutoTokenizer = AutoTokenizer
        transformers.AutoModelForSequenceClassification = AutoModelForSequenceClassification
        monkeypatch.setitem(sys.modules, "torch", torch)
        monkeypatch.setitem(sys.modules, "transformers", transformers)
        return self


def make_model_dir(path: Path, id2label=None, max_length=None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "config.json").write_text("{}", encoding="utf-8")
    label_map = {"id2label": id2label or CUSTOM_ID2LABEL}
    (path / "label_map.json").write_text(json.dumps(label_map), encoding="utf-8")
    if max_length is not None:
        info = {"max_length": max_length}
        (path / "training_info.json").write_text(json.dumps(info), encoding="utf-8")
    return path


@pytest.fixture
def fake_hf(monkeypatch):
    return FakeTransformers().install(monkeypatch)


def softmax_max(row):
    exps = [math.exp(x) for x in row]
    return round(max(exps) / sum(exps), 2)


def test_xlmr_labels_come_from_label_map_with_softmax_score(tmp_path, fake_hf):
    provider = LocalXlmrProvider(make_model_dir(tmp_path / "xlmr"))

    assert provider.analyze("bad movie") == SentimentResult(
        label=SentimentLabel.NEGATIVE, score=softmax_max(WORD_LOGITS[10])
    )
    assert provider.analyze("good").label == SentimentLabel.POSITIVE
    assert provider.analyze("meh").label == SentimentLabel.NEUTRAL
    assert fake_hf.model.device == "cpu"


def test_xlmr_batch_keeps_order_across_chunks(tmp_path, fake_hf):
    provider = LocalXlmrProvider(make_model_dir(tmp_path / "xlmr"), batch_size=2)
    items = [(50, "good"), (7, "bad"), (31, "meh"), (2, "bad"), (9, "good")]

    results = provider.analyze_batch(items)

    assert list(results) == [50, 7, 31, 2, 9]
    assert [results[i].label.value for i in results] == [
        "positive",
        "negative",
        "neutral",
        "negative",
        "positive",
    ]
    assert [len(batch) for batch in fake_hf.tokenizer.padded] == [2, 2, 1]


def test_xlmr_uses_head_tail_with_training_max_length(tmp_path, fake_hf):
    provider = LocalXlmrProvider(make_model_dir(tmp_path / "xlmr", max_length=10))

    provider.analyze("good " + "x " * 100 + "bad")

    (ids,) = fake_hf.tokenizer.padded[0]
    # gövde bütçesi 8: baştan 2, sondan 6; son token "bad" korunur
    assert ids == [CLS, 12, 99, 99, 99, 99, 99, 99, 10, SEP]


def test_xlmr_default_max_length_is_256(tmp_path, fake_hf):
    provider = LocalXlmrProvider(make_model_dir(tmp_path / "xlmr"))

    provider.analyze("x " * 1000)

    assert len(fake_hf.tokenizer.padded[0][0]) == 256


def test_empty_batch_does_not_load_model(tmp_path, fake_hf):
    provider = LocalXlmrProvider(tmp_path / "missing")

    assert provider.analyze_batch([]) == {}
    assert fake_hf.loads == 0


def test_model_is_loaded_once_per_process_across_threads_and_instances(tmp_path, fake_hf):
    path = make_model_dir(tmp_path / "xlmr")
    errors: list[Exception] = []

    def work():
        try:
            LocalXlmrProvider(path).analyze("good")
        except Exception as exc:  # noqa: BLE001 - iş parçacığı hatası testte raporlanır
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert fake_hf.loads == 1
    assert fake_hf.model.calls == 8


def test_missing_model_dir_raises_clear_error(tmp_path, fake_hf):
    provider = LocalXlmrProvider(tmp_path / "nope")

    with pytest.raises(SentimentError, match="XLM-R modeli bulunamadı.*LOCAL_XLMR_MODEL_DIR"):
        provider.analyze("good")
    with pytest.raises(SentimentError):
        provider.analyze_batch([(1, "good")])


def test_failed_load_is_not_cached(tmp_path, fake_hf):
    path = tmp_path / "xlmr"
    provider = LocalXlmrProvider(path)
    with pytest.raises(SentimentError):
        provider.analyze("good")

    make_model_dir(path)

    assert provider.analyze("good").label == SentimentLabel.POSITIVE


def test_missing_label_map_raises(tmp_path, fake_hf):
    path = make_model_dir(tmp_path / "xlmr")
    (path / "label_map.json").unlink()

    with pytest.raises(SentimentError, match="label_map.json"):
        LocalXlmrProvider(path).analyze("good")


@pytest.mark.parametrize(
    "id2label",
    [
        {"0": "positive", "1": "negative", "2": "happy"},
        {"0": "positive", "2": "negative", "3": "neutral"},
    ],
)
def test_invalid_label_map_raises(tmp_path, fake_hf, id2label):
    with pytest.raises(SentimentError):
        LocalXlmrProvider(make_model_dir(tmp_path / "xlmr", id2label=id2label)).analyze("good")


def test_label_count_must_match_model(tmp_path, monkeypatch):
    FakeTransformers(num_labels=5).install(monkeypatch)

    with pytest.raises(SentimentError, match="5 sınıflı"):
        LocalXlmrProvider(make_model_dir(tmp_path / "xlmr")).analyze("good")


def test_missing_torch_raises_install_hint(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "transformers", None)

    with pytest.raises(SentimentError, match="requirements-local-model.txt"):
        LocalXlmrProvider(make_model_dir(tmp_path / "xlmr")).analyze("good")


def test_inference_error_becomes_sentiment_error(tmp_path, fake_hf):
    fake_hf.model.error = RuntimeError("bellek yetmedi")

    with pytest.raises(SentimentError, match="bellek yetmedi"):
        LocalXlmrProvider(make_model_dir(tmp_path / "xlmr")).analyze_batch([(1, "good")])


# --- TF-IDF (sahte joblib) ---------------------------------------------------------------


class FakePipeline:
    def __init__(self, classes=("negative", "neutral", "positive")):
        self.classes_ = list(classes)
        self.calls: list[list[str]] = []

    def predict_proba(self, texts):
        self.calls.append(list(texts))
        table = {
            "good": [0.1, 0.2, 0.7],
            "bad": [0.804, 0.1, 0.096],
            "meh": [0.3, 0.4, 0.3],
        }
        return [table[t] for t in texts]


def install_joblib(monkeypatch, loaded):
    joblib = ModuleType("joblib")
    joblib.loads = 0

    def load(path):
        joblib.loads += 1
        if isinstance(loaded, Exception):
            raise loaded
        return loaded

    joblib.load = load
    monkeypatch.setitem(sys.modules, "joblib", joblib)
    return joblib


def model_file(tmp_path):
    path = tmp_path / "tfidf_lr.joblib"
    path.write_bytes(b"fake")
    return path


def test_tfidf_maps_classes_and_rounds_probability(tmp_path, monkeypatch):
    install_joblib(monkeypatch, {"model": FakePipeline(), "n_train": 10})
    provider = LocalTfidfProvider(model_file(tmp_path))

    assert provider.analyze("bad") == SentimentResult(label=SentimentLabel.NEGATIVE, score=0.8)
    assert provider.analyze("meh").label == SentimentLabel.NEUTRAL


def test_tfidf_batch_keeps_order_and_loads_once(tmp_path, monkeypatch):
    pipeline = FakePipeline()
    joblib = install_joblib(monkeypatch, pipeline)
    provider = LocalTfidfProvider(model_file(tmp_path), batch_size=2)

    results = provider.analyze_batch([(3, "good"), (1, "bad"), (2, "meh")])
    provider.analyze("good")

    assert {i: r.label.value for i, r in results.items()} == {
        3: "positive",
        1: "negative",
        2: "neutral",
    }
    assert list(results) == [3, 1, 2]
    assert pipeline.calls == [["good", "bad"], ["meh"], ["good"]]
    assert joblib.loads == 1


def test_tfidf_missing_file_raises(tmp_path, monkeypatch):
    install_joblib(monkeypatch, FakePipeline())

    with pytest.raises(SentimentError, match="TF-IDF modeli bulunamadı.*train_baseline"):
        LocalTfidfProvider(tmp_path / "yok.joblib").analyze("good")


def test_tfidf_unreadable_file_raises(tmp_path, monkeypatch):
    install_joblib(monkeypatch, EOFError("bozuk dosya"))

    with pytest.raises(SentimentError, match="yüklenemedi"):
        LocalTfidfProvider(model_file(tmp_path)).analyze("good")


@pytest.mark.parametrize("loaded", [{"model": object()}, FakePipeline(("pos", "neg", "neu"))])
def test_tfidf_invalid_model_raises(tmp_path, monkeypatch, loaded):
    install_joblib(monkeypatch, loaded)

    with pytest.raises(SentimentError):
        LocalTfidfProvider(model_file(tmp_path)).analyze("good")


def test_missing_joblib_raises_install_hint(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "joblib", None)

    with pytest.raises(SentimentError, match="requirements-local-model.txt"):
        LocalTfidfProvider(model_file(tmp_path)).analyze("good")
