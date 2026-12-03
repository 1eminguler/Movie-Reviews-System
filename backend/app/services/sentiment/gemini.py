import httpx
from google import genai
from google.genai import errors, types

from app.services.sentiment.base import (
    SentimentBatchItem,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
)
from app.services.sentiment.llm import (
    BATCH_SYSTEM_INSTRUCTION,
    SYSTEM_INSTRUCTION,
    TRANSIENT_STATUS_CODES,
    batch_prompt,
    load_json,
    parse_batch,
    parse_result,
    single_prompt,
)


class GeminiProvider:
    def __init__(
        self,
        client: genai.Client,
        model: str,
        timeout_ms: int | None = None,
        batch_timeout_ms: int | None = None,
    ) -> None:
        self.client = client
        self.model = model
        self.timeout_ms = timeout_ms
        self.batch_timeout_ms = batch_timeout_ms

    def analyze(self, text: str) -> SentimentResult:
        response_text = self._generate(single_prompt(text), SYSTEM_INSTRUCTION, SentimentResult)
        return parse_result(response_text, "Gemini")

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        if not items:
            return {}
        response_text = self._generate(
            batch_prompt(items),
            BATCH_SYSTEM_INSTRUCTION,
            list[SentimentBatchItem],
            timeout_ms=self.batch_timeout_ms,
        )
        return parse_batch(load_json(response_text, "Gemini"), items, "Gemini")

    def _generate(
        self,
        contents: str,
        system_instruction: str,
        schema: object,
        timeout_ms: int | None = None,
    ) -> str:
        # timeout_ms yoksa istemcinin (tek yorum) timeout'u geçerlidir.
        http_options = types.HttpOptions(timeout=timeout_ms) if timeout_ms else None
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=0,
                    http_options=http_options,
                ),
            )
        except errors.APIError as exc:
            if exc.code == 429:
                raise SentimentRateLimitError("Gemini kotası doldu (429)") from exc
            if exc.code in TRANSIENT_STATUS_CODES:
                raise SentimentTransientError(f"Gemini API hatası ({exc.code})") from exc
            raise SentimentError(f"Gemini API hatası ({exc.code})") from exc
        except httpx.HTTPError as exc:
            # Timeout, bağlantı ve protokol hataları: ağ kaynaklı, geçici.
            raise SentimentTransientError(f"Gemini'ye ulaşılamadı: {type(exc).__name__}") from exc
        return response.text or ""
