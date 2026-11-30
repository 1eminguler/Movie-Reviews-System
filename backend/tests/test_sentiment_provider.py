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
    SentimentTransientError,
    build_sentiment_provider,
)
from app.services.sentiment.provider import build_http_options


def make_provider(*, text=None, raises=None, model="test-model", batch_timeout_ms=None):
    client = MagicMock()
    if raises is not None:
        client.models.generate_content.side_effect = raises
    else:
        client.models.generate_content.return_value = SimpleNamespace(text=text)
    provider = GeminiProvider(client=client, model=model, batch_timeout_ms=batch_timeout_ms)
    return provider, client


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


TRANSIENT_ERRORS = [
    api_error(500, "INTERNAL"),
    api_error(502, "BAD_GATEWAY"),
    api_error(503, "UNAVAILABLE"),
    api_error(504, "DEADLINE_EXCEEDED"),
    httpx.ReadTimeout("timed out"),
    httpx.ConnectTimeout("timed out"),
    httpx.ConnectError("no route"),
    httpx.RemoteProtocolError("server disconnected"),
]

PERMANENT_API_ERRORS = [
    api_error(400, "INVALID_ARGUMENT"),
    api_error(403, "PERMISSION_DENIED"),
    api_error(404, "NOT_FOUND"),
]


@pytest.mark.parametrize("method", ["analyze", "analyze_batch"])
@pytest.mark.parametrize("exc", TRANSIENT_ERRORS)
def test_server_timeout_and_network_errors_are_transient(exc, method):
    provider, _ = make_provider(raises=exc)

    with pytest.raises(SentimentTransientError) as info:
        call(provider, method)

    assert not isinstance(info.value, SentimentRateLimitError)


@pytest.mark.parametrize("method", ["analyze", "analyze_batch"])
@pytest.mark.parametrize("exc", PERMANENT_API_ERRORS)
def test_client_errors_are_permanent(exc, method):
    provider, _ = make_provider(raises=exc)

    with pytest.raises(SentimentError) as info:
        call(provider, method)

    assert not isinstance(info.value, (SentimentTransientError, SentimentRateLimitError))


@pytest.mark.parametrize("method", ["analyze", "analyze_batch"])
def test_rate_limit_is_not_transient(method):
    provider, _ = make_provider(raises=api_error(429, "RESOURCE_EXHAUSTED"))

    with pytest.raises(SentimentRateLimitError) as info:
        call(provider, method)

    assert not isinstance(info.value, SentimentTransientError)


def call(provider, method):
    if method == "analyze":
        return provider.analyze("Bir yorum")
    return provider.analyze_batch([(1, "Bir yorum")])


def settings(**overrides):
    values = {
        "DATABASE_URL": "postgresql+psycopg://x:x@localhost/x",
        "SECRET_KEY": "k" * 32,
        "GEMINI_MODEL": "gem-x",
        "GOOGLE_API_KEY": "fake-key",
        "GEMINI_TIMEOUT_SECONDS": 7,
        "GEMINI_BATCH_TIMEOUT_SECONDS": 45,
    }
    return Settings(_env_file=None, **{**values, **overrides})


def test_build_provider_uses_settings():
    provider = build_sentiment_provider(settings())

    assert isinstance(provider, GeminiProvider)
    assert provider.model == "gem-x"
    assert provider.timeout_ms == 7000
    assert provider.batch_timeout_ms == 45_000


def test_client_timeout_is_single_review_timeout_and_sdk_retry_is_off():
    options = build_http_options(settings())

    assert options.timeout == 7000
    # Yeniden denemeyi yalnızca toplu işleyici yapar; SDK'nın denemesi çift bekleme yaratır.
    assert options.retry_options.attempts == 1


def test_default_batch_timeout_is_60_seconds(monkeypatch):
    monkeypatch.delenv("GEMINI_BATCH_TIMEOUT_SECONDS", raising=False)

    config = Settings(_env_file=None, DATABASE_URL="postgresql+psycopg://x@y/z", SECRET_KEY="k")

    assert config.GEMINI_BATCH_TIMEOUT_SECONDS == 60
    assert config.GEMINI_TIMEOUT_SECONDS == 10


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
def test_batch_unparseable_response_is_permanent_error(text):
    provider, _ = make_provider(text=text)

    with pytest.raises(SentimentError) as info:
        provider.analyze_batch([(1, "Bir yorum")])

    assert not isinstance(info.value, SentimentTransientError)


def test_batch_request_uses_batch_timeout_single_does_not():
    provider, client = make_provider(text="[]", batch_timeout_ms=60_000)

    provider.analyze_batch([(1, "Bir yorum")])
    batch_config = client.models.generate_content.call_args.kwargs["config"]
    client.models.generate_content.return_value = SimpleNamespace(
        text='{"label": "neutral", "score": 0.5}'
    )
    provider.analyze("Bir yorum")
    single_config = client.models.generate_content.call_args.kwargs["config"]

    assert batch_config.http_options.timeout == 60_000
    assert single_config.http_options is None


def test_unavailable_provider_batch_fails():
    provider = build_sentiment_provider(settings(GOOGLE_API_KEY=None))

    with pytest.raises(SentimentError):
        provider.analyze_batch([(1, "Bir yorum")])
