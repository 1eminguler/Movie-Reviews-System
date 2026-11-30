import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from google.genai import errors

from app.core.config import Settings
from app.core.enums import SentimentLabel
from app.services.sentiment import (
    GeminiProvider,
    SentimentBatchItem,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    build_sentiment_provider,
)


def make_provider(*, text=None, raises=None, model="test-model"):
    client = MagicMock()
    if raises is not None:
        client.models.generate_content.side_effect = raises
    else:
        client.models.generate_content.return_value = SimpleNamespace(text=text)
    return GeminiProvider(client=client, model=model), client


def api_error(code, status):
    return errors.APIError(code, {"error": {"code": code, "message": "x", "status": status}})


def test_valid_json_returns_result():
    provider, _ = make_provider(text='{"label": "positive", "score": 0.923}')

    result = provider.analyze("Harika bir filmdi")

    assert result == SentimentResult(label=SentimentLabel.POSITIVE, score=0.92)


def test_request_uses_configured_model_and_json_schema():
    provider, client = make_provider(text='{"label": "neutral", "score": 0.5}', model="gem-x")

    provider.analyze("Fena değildi")

    kwargs = client.models.generate_content.call_args.kwargs
    assert kwargs["model"] == "gem-x"
    assert "Fena değildi" in kwargs["contents"]
    config = kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is SentimentResult
    for label in SentimentLabel:
        assert label.value in config.system_instruction


def test_long_review_is_truncated_before_sending():
    provider, client = make_provider(text='{"label": "neutral", "score": 0.5}')

    provider.analyze("a" * 50_000)

    assert len(client.models.generate_content.call_args.kwargs["contents"]) < 10_000


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "",
        None,
        '{"label": "happy", "score": 0.5}',
        '{"label": "positive", "score": 1.5}',
        '{"label": "positive"}',
    ],
)
def test_invalid_response_raises_sentiment_error(text):
    provider, _ = make_provider(text=text)

    with pytest.raises(SentimentError):
        provider.analyze("Bir yorum")


def test_rate_limit_raises_rate_limit_error():
    provider, _ = make_provider(raises=api_error(429, "RESOURCE_EXHAUSTED"))

    with pytest.raises(SentimentRateLimitError):
        provider.analyze("Bir yorum")


@pytest.mark.parametrize(
    "exc",
    [
        api_error(500, "INTERNAL"),
        api_error(400, "INVALID_ARGUMENT"),
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("no route"),
    ],
)
def test_api_timeout_and_network_errors_raise_sentiment_error(exc):
    provider, _ = make_provider(raises=exc)

    with pytest.raises(SentimentError) as info:
        provider.analyze("Bir yorum")

    assert not isinstance(info.value, SentimentRateLimitError)


def settings(**overrides):
    values = {
        "DATABASE_URL": "postgresql+psycopg://x:x@localhost/x",
        "SECRET_KEY": "k" * 32,
        "GEMINI_MODEL": "gem-x",
        "GOOGLE_API_KEY": "fake-key",
        "GEMINI_TIMEOUT_SECONDS": 7,
    }
    return Settings(_env_file=None, **{**values, **overrides})


def test_build_provider_uses_settings():
    provider = build_sentiment_provider(settings())

    assert isinstance(provider, GeminiProvider)
    assert provider.model == "gem-x"
    assert provider.timeout_ms == 7000


@pytest.mark.parametrize("key", [None, ""])
def test_build_provider_without_api_key_always_fails(key):
    provider = build_sentiment_provider(settings(GOOGLE_API_KEY=key))

    with pytest.raises(SentimentError):
        provider.analyze("Bir yorum")


def test_default_gemini_model_is_flash_lite(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    config = Settings(_env_file=None, DATABASE_URL="postgresql+psycopg://x@y/z", SECRET_KEY="k")

    assert config.GEMINI_MODEL == "gemini-3.5-flash-lite"


# --- 5.4 analyze_batch ------------------------------------------------------------


def batch_json(*items):
    return json.dumps([{"id": i, "label": label, "score": score} for i, label, score in items])


def test_batch_sends_all_reviews_in_one_request():
    provider, client = make_provider(
        text=batch_json((7, "positive", 0.913), (9, "negative", 0.8)), model="gem-x"
    )

    results = provider.analyze_batch([(7, "Harika"), (9, "Berbat")])

    assert results == {
        7: SentimentResult(label=SentimentLabel.POSITIVE, score=0.91),
        9: SentimentResult(label=SentimentLabel.NEGATIVE, score=0.8),
    }
    client.models.generate_content.assert_called_once()
    kwargs = client.models.generate_content.call_args.kwargs
    assert kwargs["model"] == "gem-x"
    sent = json.loads(kwargs["contents"])
    assert sent == [{"id": 7, "text": "Harika"}, {"id": 9, "text": "Berbat"}]
    config = kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema == list[SentimentBatchItem]
    for label in SentimentLabel:
        assert label.value in config.system_instruction


def test_batch_empty_input_makes_no_request():
    provider, client = make_provider(text="[]")

    assert provider.analyze_batch([]) == {}
    client.models.generate_content.assert_not_called()


def test_batch_truncates_each_long_review():
    provider, client = make_provider(text=batch_json((1, "neutral", 0.5), (2, "neutral", 0.5)))

    provider.analyze_batch([(1, "a" * 50_000), (2, "b" * 50_000)])

    sent = json.loads(client.models.generate_content.call_args.kwargs["contents"])
    assert all(len(item["text"]) < 10_000 for item in sent)


def test_batch_missing_extra_duplicate_and_invalid_items_are_left_out():
    provider, _ = make_provider(
        text=json.dumps(
            [
                {"id": 1, "label": "positive", "score": 0.9},
                {"id": 99, "label": "positive", "score": 0.9},
                {"id": 3, "label": "happy", "score": 0.9},
                {"id": 4, "label": "neutral", "score": 0.4},
                {"id": 4, "label": "negative", "score": 0.6},
                {"id": 5, "label": "negative", "score": 1.5},
                "garbage",
            ]
        )
    )

    results = provider.analyze_batch([(i, f"yorum {i}") for i in range(1, 7)])

    assert results == {1: SentimentResult(label=SentimentLabel.POSITIVE, score=0.9)}


@pytest.mark.parametrize(
    "text", ["not json", "", None, '{"id": 1, "label": "positive", "score": 0.5}']
)
def test_batch_unparseable_response_raises_sentiment_error(text):
    provider, _ = make_provider(text=text)

    with pytest.raises(SentimentError):
        provider.analyze_batch([(1, "Bir yorum")])


def test_batch_rate_limit_raises_rate_limit_error():
    provider, _ = make_provider(raises=api_error(429, "RESOURCE_EXHAUSTED"))

    with pytest.raises(SentimentRateLimitError):
        provider.analyze_batch([(1, "Bir yorum")])


@pytest.mark.parametrize("exc", [api_error(500, "INTERNAL"), httpx.ReadTimeout("timed out")])
def test_batch_other_errors_raise_sentiment_error(exc):
    provider, _ = make_provider(raises=exc)

    with pytest.raises(SentimentError) as info:
        provider.analyze_batch([(1, "Bir yorum")])

    assert not isinstance(info.value, SentimentRateLimitError)


def test_unavailable_provider_batch_fails():
    provider = build_sentiment_provider(settings(GOOGLE_API_KEY=None))

    with pytest.raises(SentimentError):
        provider.analyze_batch([(1, "Bir yorum")])
