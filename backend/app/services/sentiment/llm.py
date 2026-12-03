"""LLM tabanlı sağlayıcıların (Gemini, Groq) ortak prompt'u, çıktı şeması ve yanıt doğrulaması."""

import json
from collections import Counter

from pydantic import ValidationError

from app.core.enums import SentimentLabel
from app.services.sentiment.base import SentimentBatchItem, SentimentError, SentimentResult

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

BATCH_ITEM_FORMAT = (
    f'{{"id": yorumun id\'si (aynen), "label": {LABELS} etiketlerinden biri, "score": 0.0-1.0}}'
)


def batch_instruction(output_format: str) -> str:
    """Toplu analiz talimatı; `output_format` yanıtın JSON kalıbıdır (sağlayıcıya göre)."""
    return f"""Sen bir film yorumu duygu analizi sınıflandırıcısısın.
Sana [{{"id": ..., "text": ...}}] biçiminde bir JSON listesi halinde birden çok yorum verilir.
Yorumlar Türkçe ya da İngilizce olabilir; her yorumu diğerlerinden BAĞIMSIZ değerlendir ve
yalnızca o yorumun yazarının filme karşı tutumuna bak.
Her yorum için tam bir öğe içeren SADECE şu JSON {output_format}
score = seçtiğin etiketin güven düzeyi."""


BATCH_SYSTEM_INSTRUCTION = batch_instruction(f"listesini döndür:\n[{BATCH_ITEM_FORMAT}]")


def single_prompt(text: str) -> str:
    return f'Yorum: """{text[:MAX_REVIEW_CHARS]}"""'


def batch_prompt(items: list[tuple[int, str]]) -> str:
    return json.dumps(
        [{"id": review_id, "text": text[:MAX_REVIEW_CHARS]} for review_id, text in items],
        ensure_ascii=False,
    )


def parse_result(response_text: str | None, source: str) -> SentimentResult:
    try:
        result = SentimentResult.model_validate_json(response_text or "")
    except ValidationError as exc:
        raise SentimentError(f"{source} geçersiz yanıt döndürdü") from exc
    return SentimentResult(label=result.label, score=round(result.score, 2))


def parse_batch(
    raw_items: object, items: list[tuple[int, str]], source: str
) -> dict[int, SentimentResult]:
    if not isinstance(raw_items, list):
        raise SentimentError(f"{source} liste yerine başka bir yanıt döndürdü")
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


def load_json(response_text: str | None, source: str) -> object:
    try:
        return json.loads(response_text or "")
    except json.JSONDecodeError as exc:
        raise SentimentError(f"{source} geçersiz yanıt döndürdü") from exc
