"""Yedek zincir: birincil sağlayıcı kota (429) ya da geçici hata verince sıradaki sağlayıcı denenir.

Kalıcı hatada (geçersiz yanıt, 4xx) yedeğe geçilmez: aynı girdi yedekte de büyük olasılıkla hatalıdır
ve birincil sessizce değişmemelidir. Hepsi başarısızsa son hata türüyle fırlatılır; böylece
analyze_pending'in 429 → dur / geçici hata → yeniden dene davranışı korunur.
"""

import logging
from collections.abc import Callable
from typing import TypeVar

from app.services.sentiment.base import (
    SentimentProvider,
    SentimentRateLimitError,
    SentimentResult,
    SentimentTransientError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

NamedProvider = tuple[str, SentimentProvider]


class FallbackProvider:
    def __init__(self, primary: NamedProvider, fallbacks: list[NamedProvider]) -> None:
        if not fallbacks:
            raise ValueError("FallbackProvider en az bir yedek ister")
        self.primary = primary
        self.fallbacks = fallbacks

    @property
    def chain(self) -> list[str]:
        return [name for name, _ in (self.primary, *self.fallbacks)]

    def analyze(self, text: str) -> SentimentResult:
        return self._run(lambda provider: provider.analyze(text))

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        if not items:
            return {}
        return self._run(lambda provider: provider.analyze_batch(items))

    def _run(self, call: Callable[[SentimentProvider], T]) -> T:
        providers = (self.primary, *self.fallbacks)
        last_error: SentimentRateLimitError | SentimentTransientError | None = None
        for index, (name, provider) in enumerate(providers):
            try:
                result = call(provider)
            except (SentimentRateLimitError, SentimentTransientError) as exc:
                last_error = exc
                if index + 1 < len(providers):
                    logger.warning(
                        "%s başarısız (%s); %s deneniyor", name, exc, providers[index + 1][0]
                    )
                continue
            if index == 0:
                logger.info("Duygu analizi sonucu: %s", name)
            else:
                logger.warning("Duygu analizi sonucu yedekten: %s", name)
            return result
        logger.warning("Zincirdeki tüm sağlayıcılar başarısız: %s", " → ".join(self.chain))
        if last_error is None:  # pragma: no cover - zincir boş olamaz (__init__)
            raise RuntimeError("Sağlayıcı zinciri boş")
        raise last_error
