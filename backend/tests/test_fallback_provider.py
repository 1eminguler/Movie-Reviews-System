import logging

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.enums import SentimentLabel
from app.services.sentiment import (
    FallbackProvider,
    GeminiProvider,
    GroqProvider,
    LocalTfidfProvider,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
    UnavailableProvider,
    build_sentiment_provider,
    describe_provider_chain,
)

POSITIVE = SentimentResult(label=SentimentLabel.POSITIVE, score=0.9)
NEGATIVE = SentimentResult(label=SentimentLabel.NEGATIVE, score=0.8)


class Stub:
    def __init__(self, result=POSITIVE, error=None):
        self.result = result
        self.error = error
        self.calls: list = []

    def analyze(self, text):
        self.calls.append(text)
        if self.error:
            raise self.error
        return self.result

    def analyze_batch(self, items):
        self.calls.append(list(items))
        if self.error:
            raise self.error
        return {review_id: self.result for review_id, _ in items}


def chain(*providers):
    named = [(f"p{i}", p) for i, p in enumerate(providers)]
    return FallbackProvider(named[0], named[1:])


# --- FallbackProvider -----------------------------------------------------------------


def test_primary_success_does_not_touch_fallback():
    primary, backup = Stub(POSITIVE), Stub(NEGATIVE)

    assert chain(primary, backup).analyze("x") == POSITIVE
    assert backup.calls == []


@pytest.mark.parametrize("error", [SentimentRateLimitError("429"), SentimentTransientError("503")])
@pytest.mark.parametrize("method", ["analyze", "analyze_batch"])
def test_rate_limit_and_transient_errors_fall_back(error, method, caplog):
    primary, backup = Stub(error=error), Stub(NEGATIVE)
    provider = chain(primary, backup)

    with caplog.at_level(logging.INFO, logger="app.services.sentiment.fallback"):
        if method == "analyze":
            assert provider.analyze("x") == NEGATIVE
        else:
            assert provider.analyze_batch([(1, "x"), (2, "y")]) == {1: NEGATIVE, 2: NEGATIVE}

    assert len(primary.calls) == 1
    assert len(backup.calls) == 1
    assert "p0 başarısız" in caplog.text
    assert "yedekten: p1" in caplog.text


def test_permanent_error_does_not_fall_back():
    primary, backup = Stub(error=SentimentError("geçersiz yanıt")), Stub()

    with pytest.raises(SentimentError, match="geçersiz yanıt") as info:
        chain(primary, backup).analyze_batch([(1, "x")])

    assert type(info.value) is SentimentError
    assert backup.calls == []


def test_permanent_error_in_fallback_stops_chain():
    first = Stub(error=SentimentRateLimitError("429"))
    second = Stub(error=SentimentError("bozuk"))
    third = Stub()

    with pytest.raises(SentimentError, match="bozuk"):
        chain(first, second, third).analyze("x")
    assert third.calls == []


def test_tries_fallbacks_in_order_until_one_succeeds():
    first = Stub(error=SentimentRateLimitError("429"))
    second = Stub(error=SentimentTransientError("timeout"))
    third = Stub(NEGATIVE)

    assert chain(first, second, third).analyze("x") == NEGATIVE
    assert [len(s.calls) for s in (first, second, third)] == [1, 1, 1]


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        ((SentimentTransientError("503"), SentimentRateLimitError("429")), SentimentRateLimitError),
        ((SentimentRateLimitError("429"), SentimentTransientError("503")), SentimentTransientError),
        ((SentimentRateLimitError("a"), SentimentRateLimitError("b")), SentimentRateLimitError),
    ],
)
def test_all_failing_raises_last_error_type(errors, expected):
    providers = [Stub(error=e) for e in errors]

    with pytest.raises(expected) as info:
        chain(*providers).analyze_batch([(1, "x")])

    assert info.value is errors[-1]


def test_empty_batch_calls_nobody():
    primary = Stub()

    assert chain(primary, Stub()).analyze_batch([]) == {}
    assert primary.calls == []


def test_fallback_provider_requires_a_fallback():
    with pytest.raises(ValueError):
        FallbackProvider(("p0", Stub()), [])


# --- Fabrika ---------------------------------------------------------------------------


def settings(**overrides):
    values = {"DATABASE_URL": "postgresql+psycopg://x@y/z", "SECRET_KEY": "k"}
    return Settings(_env_file=None, **{**values, **overrides})


def test_no_fallbacks_by_default(monkeypatch):
    monkeypatch.delenv("SENTIMENT_FALLBACK_PROVIDERS", raising=False)
    config = settings(GOOGLE_API_KEY="key")

    assert config.SENTIMENT_FALLBACK_PROVIDERS == []
    assert isinstance(build_sentiment_provider(config), GeminiProvider)


def test_gemini_with_groq_fallback_builds_chain():
    config = settings(
        GOOGLE_API_KEY="key",
        GROQ_API_KEY="groq-key",
        GROQ_MODEL="qwen/qwen3.8-27b",
        GROQ_TIMEOUT_SECONDS=12,
        SENTIMENT_FALLBACK_PROVIDERS=["groq"],
    )

    provider = build_sentiment_provider(config)

    assert isinstance(provider, FallbackProvider)
    assert provider.chain == ["gemini", "groq"]
    assert isinstance(provider.primary[1], GeminiProvider)
    groq = provider.fallbacks[0][1]
    assert isinstance(groq, GroqProvider)
    assert groq.model == "qwen/qwen3.8-27b"
    assert groq.reasoning_effort == "none"
    assert groq.client.timeout.read == 12
    assert groq.client.headers["Authorization"] == "Bearer groq-key"
    assert describe_provider_chain(provider, config) == "gemini → groq"


def test_fallbacks_parse_from_json_env(monkeypatch):
    monkeypatch.setenv("SENTIMENT_FALLBACK_PROVIDERS", '["groq", "local_tfidf"]')

    assert settings().SENTIMENT_FALLBACK_PROVIDERS == ["groq", "local_tfidf"]


def test_unknown_fallback_is_rejected():
    with pytest.raises(ValidationError):
        settings(SENTIMENT_FALLBACK_PROVIDERS=["gemini"])


@pytest.mark.parametrize("key", [None, ""])
def test_groq_without_key_is_skipped_with_warning(key, caplog):
    config = settings(GOOGLE_API_KEY="key", GROQ_API_KEY=key, SENTIMENT_FALLBACK_PROVIDERS=["groq"])

    with caplog.at_level(logging.WARNING, logger="app.services.sentiment.provider"):
        provider = build_sentiment_provider(config)

    assert isinstance(provider, GeminiProvider)
    assert "groq kurulamadı (GROQ_API_KEY tanımlı değil)" in caplog.text
    assert describe_provider_chain(provider, config) == "gemini"


def test_missing_local_model_fallback_is_skipped(tmp_path, caplog):
    config = settings(
        GOOGLE_API_KEY="key",
        GROQ_API_KEY="groq-key",
        LOCAL_TFIDF_MODEL_PATH=str(tmp_path / "yok.joblib"),
        SENTIMENT_FALLBACK_PROVIDERS=["local_tfidf", "groq"],
    )

    with caplog.at_level(logging.WARNING, logger="app.services.sentiment.provider"):
        provider = build_sentiment_provider(config)

    assert provider.chain == ["gemini", "groq"]
    assert "local_tfidf kurulamadı" in caplog.text


def test_local_fallback_with_missing_package_is_skipped(tmp_path, monkeypatch, caplog):
    model = tmp_path / "m.joblib"
    model.write_bytes(b"x")
    monkeypatch.setattr(
        "app.services.sentiment.provider.importlib.util.find_spec",
        lambda name: None if name == "sklearn" else object(),
    )
    config = settings(
        GOOGLE_API_KEY="key",
        LOCAL_TFIDF_MODEL_PATH=str(model),
        SENTIMENT_FALLBACK_PROVIDERS=["local_tfidf"],
    )

    with caplog.at_level(logging.WARNING, logger="app.services.sentiment.provider"):
        provider = build_sentiment_provider(config)

    assert isinstance(provider, GeminiProvider)
    assert "paket kurulu değil: sklearn" in caplog.text


def test_available_local_fallback_is_added_without_loading(tmp_path, monkeypatch):
    model = tmp_path / "m.joblib"
    model.write_bytes(b"x")
    monkeypatch.setattr(
        "app.services.sentiment.provider.importlib.util.find_spec", lambda name: object()
    )
    config = settings(
        GOOGLE_API_KEY="key",
        LOCAL_TFIDF_MODEL_PATH=str(model),
        SENTIMENT_FALLBACK_PROVIDERS=["local_tfidf"],
    )

    provider = build_sentiment_provider(config)

    assert provider.chain == ["gemini", "local_tfidf"]
    assert isinstance(provider.fallbacks[0][1], LocalTfidfProvider)


def test_fallback_same_as_primary_or_duplicate_is_skipped(tmp_path, monkeypatch, caplog):
    model = tmp_path / "m.joblib"
    model.write_bytes(b"x")
    monkeypatch.setattr(
        "app.services.sentiment.provider.importlib.util.find_spec", lambda name: object()
    )
    config = settings(
        SENTIMENT_PROVIDER="local_tfidf",
        LOCAL_TFIDF_MODEL_PATH=str(model),
        GROQ_API_KEY="groq-key",
        SENTIMENT_FALLBACK_PROVIDERS=["local_tfidf", "groq", "groq"],
    )

    with caplog.at_level(logging.WARNING, logger="app.services.sentiment.provider"):
        provider = build_sentiment_provider(config)

    assert provider.chain == ["local_tfidf", "groq"]
    assert caplog.text.count("zincirde zaten var") == 2


def test_primary_is_never_replaced_even_without_gemini_key():
    config = settings(
        GOOGLE_API_KEY="", GROQ_API_KEY="groq-key", SENTIMENT_FALLBACK_PROVIDERS=["groq"]
    )

    provider = build_sentiment_provider(config)

    # Birincil kullanılamıyor: kalıcı hata verir, yedeğe geçilmez (yorumlar sessizce Groq'a gitmez)
    assert isinstance(provider.primary[1], UnavailableProvider)
    with pytest.raises(SentimentError, match="GOOGLE_API_KEY"):
        provider.analyze("x")


def test_groq_api_key_is_secret():
    config = settings(GROQ_API_KEY="groq-key")

    assert "groq-key" not in repr(config)
    assert config.GROQ_API_KEY.get_secret_value() == "groq-key"
