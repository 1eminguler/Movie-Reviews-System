import json
from collections import Counter

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.core.enums import SentimentLabel
from app.services.sentiment.base import (
    SentimentBatchItem,
    SentimentError,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
)

# Sunucu kaynaklı geçici HTTP hataları; diğer 4xx'ler kalıcıdır (429 ayrıca ele alınır).
TRANSIENT_STATUS_CODES = {408, 500, 502, 503, 504}

# Çok uzun yorumlar kısaltılarak gönderilir; DB'deki metin değişmez.
MAX_REVIEW_CHARS = 8000

LABELS = ", ".join(f'"{label.value}"' for label in SentimentLabel)

SYSTEM_INSTRUCTION = f"""Sen bir film yorumu duygu analizi sınıflandırıcısısın.
Yorum Türkçe ya da İngilizce olabilir; dili ne olursa olsun yalnızca yorumun
yazarının filme karşı tutumunu değerlendir.
Yanıt olarak SADECE şu JSON nesnesini döndür:
{{"label": {LABELS} etiketlerinden biri, "score": 0.0-1.0}}
score = seçtiğin etiketin güven düzeyi."""

BATCH_SYSTEM_INSTRUCTION = f"""Sen bir film yorumu duygu analizi sınıflandırıcısısın.
Sana [{{"id": ..., "text": ...}}] biçiminde bir JSON listesi halinde birden çok yorum verilir.
Yorumlar Türkçe ya da İngilizce olabilir; her yorumu diğerlerinden BAĞIMSIZ değerlendir ve
yalnızca o yorumun yazarının filme karşı tutumuna bak.
Her yorum için tam bir öğe içeren SADECE şu JSON listesini döndür:
[{{"id": yorumun id'si (aynen), "label": {LABELS} etiketlerinden biri, "score": 0.0-1.0}}]
score = seçtiğin etiketin güven düzeyi."""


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
        response_text = self._generate(
            f'Yorum: """{text[:MAX_REVIEW_CHARS]}"""', SYSTEM_INSTRUCTION, SentimentResult
        )
        try:
            result = SentimentResult.model_validate_json(response_text)
        except ValidationError as exc:
            raise SentimentError("Gemini geçersiz yanıt döndürdü") from exc
        return SentimentResult(label=result.label, score=round(result.score, 2))

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        if not items:
            return {}
        contents = json.dumps(
            [{"id": review_id, "text": text[:MAX_REVIEW_CHARS]} for review_id, text in items],
            ensure_ascii=False,
        )
        response_text = self._generate(
            contents,
            BATCH_SYSTEM_INSTRUCTION,
            list[SentimentBatchItem],
            timeout_ms=self.batch_timeout_ms,
        )
        try:
            raw_items = json.loads(response_text)
        except json.JSONDecodeError as exc:
            raise SentimentError("Gemini geçersiz yanıt döndürdü") from exc
        if not isinstance(raw_items, list):
            raise SentimentError("Gemini liste yerine başka bir yanıt döndürdü")

        parsed: list[SentimentBatchItem] = []
        for raw in raw_items:
            try:
                parsed.append(SentimentBatchItem.model_validate(raw))
            except ValidationError:
                continue
        # İstenmeyen, birden çok kez dönen ya da geçersiz id'ler yazılmaz; o yorumlar pending kalır.
        requested = {review_id for review_id, _ in items}
        seen = Counter(item.id for item in parsed)
        return {
            item.id: SentimentResult(label=item.label, score=round(item.score, 2))
            for item in parsed
            if item.id in requested and seen[item.id] == 1
        }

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
