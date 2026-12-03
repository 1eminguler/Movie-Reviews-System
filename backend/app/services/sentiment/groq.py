"""Groq (OpenAI uyumlu chat completions) ile duygu analizi; Gemini'nin yedeği olarak kullanılır.

SDK yok: istek httpx ile atılır. Prompt, etiketler ve doğrulama Gemini ile aynıdır (llm.py).
Yanıt JSON nesne modunda (`json_object`) istenir; şema, Gemini'deki gibi pydantic ile doğrulanır.
Strict JSON Schema modu kullanılmaz: qwen/qwen3.8-27b ile toplu isteklerin bir kısmı
`400 json_validate_failed` ile döndü (5 denemede 2), `json_object` modu 5/5 doğru sonuç verdi.
Ücretsiz katmanın dakikalık token sınırı (TPM) düşük olduğu için toplu istek, tahmini token
sayısına göre sırayla gönderilen parçalara bölünür.
"""

from typing import Any

import httpx

from app.services.sentiment.base import (
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
)
from app.services.sentiment.llm import (
    BATCH_ITEM_FORMAT,
    MAX_REVIEW_CHARS,
    SYSTEM_INSTRUCTION,
    TRANSIENT_STATUS_CODES,
    batch_instruction,
    batch_prompt,
    load_json,
    parse_batch,
    parse_result,
    single_prompt,
)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
SOURCE = "Groq"

# JSON nesne modu kökte nesne ister: toplu yanıt {"results": [...]} içinde gelir.
GROQ_BATCH_SYSTEM_INSTRUCTION = batch_instruction(
    f'nesnesini döndür:\n{{"results": [{BATCH_ITEM_FORMAT}]}}'
)

# Token tahmini (tokenizer'sız, temkinli): ~3 karakter = 1 token, yorum başına JSON payı.
CHARS_PER_TOKEN = 3
ITEM_OVERHEAD_TOKENS = 12
# Bir istekteki yorumların tahmini toplam token'ı; sistem talimatı ve yanıt bunun dışında.
# 8K TPM içinde kalmak için en uzun (8000 karakterlik) tek yorum da sığar.
DEFAULT_MAX_BATCH_TOKENS = 3000
OUTPUT_TOKENS_PER_ITEM = 40
OUTPUT_TOKENS_BASE = 64


def estimate_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN) + ITEM_OVERHEAD_TOKENS


def split_by_tokens(
    items: list[tuple[int, str]], max_tokens: int, max_chars: int
) -> list[list[tuple[int, str]]]:
    """Sırayı koruyarak parçalara böler; tek yorum sınırı aşsa bile kendi parçasında gider."""
    chunks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    used = 0
    for review_id, text in items:
        cost = estimate_tokens(text[:max_chars])
        if current and used + cost > max_tokens:
            chunks.append(current)
            current, used = [], 0
        current.append((review_id, text))
        used += cost
    if current:
        chunks.append(current)
    return chunks


def default_reasoning_effort(model: str) -> str | None:
    # Qwen3 modelleri varsayılan olarak düşünme (reasoning) yapabilir; sınıflandırmada gereksiz.
    return "none" if model.startswith("qwen/qwen3") else None


class GroqProvider:
    def __init__(
        self,
        client: httpx.Client,
        model: str,
        reasoning_effort: str | None = None,
        max_batch_tokens: int = DEFAULT_MAX_BATCH_TOKENS,
    ) -> None:
        self.client = client
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.max_batch_tokens = max_batch_tokens

    def analyze(self, text: str) -> SentimentResult:
        content = self._complete(SYSTEM_INSTRUCTION, single_prompt(text), 64)
        return parse_result(content, SOURCE)

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        results: dict[int, SentimentResult] = {}
        # Bir parça hata verirse tüm çağrı hata verir (429/geçici hata yukarıda ele alınır);
        # önceki parçaların sonuçları yazılmaz, o yorumlar pending kalıp yeniden denenir.
        for chunk in split_by_tokens(items, self.max_batch_tokens, MAX_REVIEW_CHARS):
            content = self._complete(
                GROQ_BATCH_SYSTEM_INSTRUCTION,
                batch_prompt(chunk),
                OUTPUT_TOKENS_BASE + OUTPUT_TOKENS_PER_ITEM * len(chunk),
            )
            payload = load_json(content, SOURCE)
            raw_items = payload.get("results") if isinstance(payload, dict) else payload
            results.update(parse_batch(raw_items, chunk, SOURCE))
        return results

    def _complete(self, system: str, user: str, max_tokens: int) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_completion_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        try:
            response = self.client.post("/chat/completions", json=body)
        except httpx.HTTPError as exc:
            # Timeout, bağlantı ve protokol hataları: ağ kaynaklı, geçici.
            raise SentimentTransientError(f"Groq'a ulaşılamadı: {type(exc).__name__}") from exc
        status = response.status_code
        if status == 429:
            raise SentimentRateLimitError("Groq kotası doldu (429)")
        if status in TRANSIENT_STATUS_CODES:
            raise SentimentTransientError(f"Groq API hatası ({status})")
        if status >= 400:
            # ör. 400 json_validate_failed: model geçerli JSON üretemedi (Gemini'deki geçersiz yanıt)
            raise SentimentError(f"Groq API hatası ({status}{_error_code(response)})")
        try:
            return response.json()["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise SentimentError("Groq geçersiz yanıt döndürdü") from exc


def _error_code(response: httpx.Response) -> str:
    try:
        code = response.json()["error"].get("code")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    return f": {code}" if isinstance(code, str) else ""


def build_groq_client(api_key: str, timeout_seconds: float) -> httpx.Client:
    return httpx.Client(
        base_url=GROQ_BASE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=timeout_seconds,
    )
