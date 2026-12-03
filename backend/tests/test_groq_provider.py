"""GroqProvider: gerçek ağa çıkılmaz, istekler httpx.MockTransport ile yanıtlanır."""

import json

import httpx
import pytest

from app.core.enums import SentimentLabel
from app.services.sentiment import (
    GroqProvider,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
)
from app.services.sentiment.groq import (
    GROQ_BASE_URL,
    default_reasoning_effort,
    estimate_tokens,
    split_by_tokens,
)
from app.services.sentiment.llm import MAX_REVIEW_CHARS, SYSTEM_INSTRUCTION


def completion(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def make_provider(handler, **kwargs):
    requests: list[dict] = []

    def record(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        return handler(body)

    client = httpx.Client(base_url=GROQ_BASE_URL, transport=httpx.MockTransport(record))
    return GroqProvider(client=client, model="qwen/qwen3.8-27b", **kwargs), requests


def batch_echo(body):
    """Her yorum için id'yi aynen, metne göre etiketle döndürür."""
    items = json.loads(body["messages"][1]["content"])
    label = {"iyi": "positive", "kötü": "negative"}
    return completion(
        json.dumps(
            {
                "results": [
                    {"id": i["id"], "label": label.get(i["text"], "neutral"), "score": 0.876}
                    for i in items
                ]
            }
        )
    )


def test_single_review_success_uses_gemini_prompt_and_json_mode():
    provider, requests = make_provider(
        lambda body: completion('{"label": "positive", "score": 0.913}'), reasoning_effort="none"
    )

    result = provider.analyze("Great movie")

    assert result == SentimentResult(label=SentimentLabel.POSITIVE, score=0.91)
    (body,) = requests
    assert body["model"] == "qwen/qwen3.8-27b"
    assert body["temperature"] == 0
    assert body["reasoning_effort"] == "none"
    assert body["messages"][0] == {"role": "system", "content": SYSTEM_INSTRUCTION}
    assert "Great movie" in body["messages"][1]["content"]
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_completion_tokens"] > 0


def test_reasoning_effort_is_omitted_when_not_set():
    provider, requests = make_provider(
        lambda body: completion('{"label": "neutral", "score": 0.5}')
    )

    provider.analyze("Okay")

    assert "reasoning_effort" not in requests[0]


def test_default_reasoning_effort_only_for_qwen3():
    assert default_reasoning_effort("qwen/qwen3.8-27b") == "none"
    assert default_reasoning_effort("openai/gpt-oss-20b") is None


def test_long_review_is_truncated_like_gemini():
    provider, requests = make_provider(
        lambda body: completion('{"label": "neutral", "score": 0.5}')
    )

    provider.analyze("a" * 50_000)

    assert len(requests[0]["messages"][1]["content"]) < MAX_REVIEW_CHARS + 100


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (429, SentimentRateLimitError),
        (408, SentimentTransientError),
        (500, SentimentTransientError),
        (502, SentimentTransientError),
        (503, SentimentTransientError),
        (504, SentimentTransientError),
        (400, SentimentError),
        (401, SentimentError),
        (404, SentimentError),
        (413, SentimentError),
    ],
)
@pytest.mark.parametrize("method", ["analyze", "analyze_batch"])
def test_http_errors_are_mapped_like_gemini(status, error, method):
    provider, _ = make_provider(
        lambda body: httpx.Response(status, json={"error": {"message": "x", "type": "t"}})
    )

    with pytest.raises(error) as info:
        if method == "analyze":
            provider.analyze("Great")
        else:
            provider.analyze_batch([(1, "Great")])

    if error is SentimentError:
        assert not isinstance(info.value, (SentimentRateLimitError, SentimentTransientError))
    assert str(status) in str(info.value)


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ReadTimeout("zaman aşımı"),
        httpx.ConnectTimeout("bağlanamadı"),
        httpx.ConnectError("ağ yok"),
        httpx.RemoteProtocolError("kesildi"),
    ],
)
def test_timeout_and_network_errors_are_transient(exc):
    def handler(body):
        raise exc

    provider, _ = make_provider(handler)

    with pytest.raises(SentimentTransientError, match=type(exc).__name__):
        provider.analyze("Great")


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "",
        None,
        '{"label": "happy", "score": 0.5}',
        '{"label": "positive", "score": 1.5}',
        '{"label": "positive"}',
    ],
)
def test_invalid_single_response_is_permanent_error(content):
    provider, _ = make_provider(lambda body: completion(content))

    with pytest.raises(SentimentError) as info:
        provider.analyze("Great")

    assert type(info.value) is SentimentError


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="html, json değil"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"unexpected": True}),
    ],
)
def test_malformed_envelope_is_permanent_error(response):
    provider, _ = make_provider(lambda body: response)

    with pytest.raises(SentimentError) as info:
        provider.analyze("Great")

    assert type(info.value) is SentimentError


@pytest.mark.parametrize("content", ["not json", '"string"', '{"results": "x"}', "[]x"])
def test_batch_unparseable_response_is_permanent_error(content):
    provider, _ = make_provider(lambda body: completion(content))

    with pytest.raises(SentimentError):
        provider.analyze_batch([(1, "iyi")])


def test_batch_success_maps_ids_and_skips_invalid_items():
    content = json.dumps(
        {
            "results": [
                {"id": 1, "label": "positive", "score": 0.9},
                {"id": 2, "label": "happy", "score": 0.9},
                {"id": 3, "label": "negative", "score": 0.7},
                {"id": 3, "label": "negative", "score": 0.7},
                {"id": 99, "label": "neutral", "score": 0.5},
            ]
        }
    )
    provider, requests = make_provider(lambda body: completion(content))

    results = provider.analyze_batch([(1, "a"), (2, "b"), (3, "c"), (4, "d")])

    # 2 geçersiz etiket, 3 iki kez döndü, 4 yanıtta yok, 99 istenmedi: yalnızca 1 yazılır
    assert results == {1: SentimentResult(label=SentimentLabel.POSITIVE, score=0.9)}
    assert len(requests) == 1
    assert requests[0]["response_format"] == {"type": "json_object"}
    assert '"results"' in requests[0]["messages"][0]["content"]


def test_empty_batch_makes_no_request():
    provider, requests = make_provider(batch_echo)

    assert provider.analyze_batch([]) == {}
    assert requests == []


def test_batch_is_split_by_token_estimate_and_keeps_order():
    items = [(10, "iyi"), (20, "kötü" + " x" * 300), (30, "meh"), (40, "iyi"), (50, "kötü")]
    budget = estimate_tokens(items[1][1]) + estimate_tokens("iyi")
    provider, requests = make_provider(batch_echo, max_batch_tokens=budget)

    results = provider.analyze_batch(items)

    sent = [[i["id"] for i in json.loads(r["messages"][1]["content"])] for r in requests]
    assert sent == [[10, 20], [30, 40, 50]]
    assert list(results) == [10, 20, 30, 40, 50]
    assert results[10].label == SentimentLabel.POSITIVE
    assert results[20].label == SentimentLabel.NEUTRAL
    assert results[50].label == SentimentLabel.NEGATIVE
    assert all(r.score == 0.88 for r in results.values())
    # Yanıt bütçesi parçadaki yorum sayısıyla ölçeklenir
    assert requests[1]["max_completion_tokens"] > requests[0]["max_completion_tokens"]


def test_rate_limit_in_later_chunk_raises_rate_limit():
    calls = []

    def handler(body):
        calls.append(body)
        return batch_echo(body) if len(calls) == 1 else httpx.Response(429, json={})

    provider, _ = make_provider(handler, max_batch_tokens=estimate_tokens("iyi"))

    with pytest.raises(SentimentRateLimitError):
        provider.analyze_batch([(1, "iyi"), (2, "iyi")])
    assert len(calls) == 2


def test_split_by_tokens_truncates_before_estimating_and_never_drops_items():
    huge = "x" * (MAX_REVIEW_CHARS * 5)
    items = [(1, huge), (2, "kısa"), (3, huge)]

    chunks = split_by_tokens(
        items, max_tokens=estimate_tokens("x" * MAX_REVIEW_CHARS), max_chars=MAX_REVIEW_CHARS
    )

    assert [[i for i, _ in c] for c in chunks] == [[1], [2], [3]]


def test_longest_truncated_review_fits_default_budget():
    from app.services.sentiment.groq import DEFAULT_MAX_BATCH_TOKENS

    assert estimate_tokens("x" * MAX_REVIEW_CHARS) <= DEFAULT_MAX_BATCH_TOKENS


def test_json_validate_failed_is_permanent_and_reports_code():
    error = {
        "error": {
            "message": "Generated JSON does not match the expected schema.",
            "type": "invalid_request_error",
            "code": "json_validate_failed",
        }
    }
    provider, _ = make_provider(lambda body: httpx.Response(400, json=error))

    with pytest.raises(SentimentError, match=r"400: json_validate_failed") as info:
        provider.analyze_batch([(1, "iyi")])

    assert type(info.value) is SentimentError
