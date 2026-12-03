"""Gerçek yerel modellerle uçtan uca duman testi.

`local_model` işaretli: varsayılan pytest çalıştırmasında hariçtir (pyproject addopts), CI'ın
"atlanan test yok" kontrolünü etkilemez. Çalıştırmak için (requirements-local-model.txt kurulu):
    python -m pytest -m local_model
Model dosyası ya da paket yoksa atlanır.
"""

import pytest

from app.core.config import Settings
from app.core.enums import SentimentLabel
from app.services.sentiment import LocalProvider, build_sentiment_provider

pytestmark = pytest.mark.local_model

REVIEWS = [
    (11, "Absolutely wonderful film, the acting and the music were brilliant. I loved it."),
    (22, "Berbat bir filmdi, zamanımı boşa harcadım. Kimseye tavsiye etmem."),
    (33, "This was the worst movie I have seen in years, boring and badly written."),
]


@pytest.mark.parametrize(
    ("provider_name", "packages"),
    [("local_xlmr", ("torch", "transformers")), ("local_tfidf", ("joblib", "sklearn"))],
)
def test_real_local_model_predicts(provider_name, packages):
    for package in packages:
        pytest.importorskip(package)
    provider = build_sentiment_provider(
        Settings(SENTIMENT_PROVIDER=provider_name, LOCAL_MODEL_BATCH_SIZE=2)
    )
    assert isinstance(provider, LocalProvider)
    if not provider.path.exists():
        pytest.skip(f"model yok: {provider.path}")

    results = provider.analyze_batch(REVIEWS)

    assert list(results) == [11, 22, 33]
    assert all(0 <= r.score <= 1 for r in results.values())
    assert results[11].label == SentimentLabel.POSITIVE
    assert results[33].label == SentimentLabel.NEGATIVE
    assert provider.analyze(REVIEWS[0][1]).label == SentimentLabel.POSITIVE
