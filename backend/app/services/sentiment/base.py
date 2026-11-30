from typing import Protocol

from pydantic import BaseModel, Field

from app.core.enums import SentimentLabel


class SentimentResult(BaseModel):
    label: SentimentLabel
    score: float = Field(ge=0, le=1, description="Etiketin güven düzeyi (0-1)")


class SentimentBatchItem(BaseModel):
    id: int = Field(description="İstekte verilen yorum id'si")
    label: SentimentLabel
    score: float = Field(ge=0, le=1, description="Etiketin güven düzeyi (0-1)")


class SentimentError(Exception):
    """Analiz yapılamadı: geçersiz yanıt, timeout, ağ ya da API hatası."""


class SentimentRateLimitError(SentimentError):
    """Sağlayıcı kotası doldu (HTTP 429); daha sonra yeniden denenebilir."""


class SentimentTransientError(SentimentError):
    """Geçici hata (5xx, timeout, ağ); kısa süre sonra yeniden denenebilir."""


class SentimentProvider(Protocol):
    def analyze(self, text: str) -> SentimentResult: ...

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        """Birden çok yorumu tek istekte analiz eder.

        Yanıtta olmayan id'ler sonuçta yer almaz (pending kalır). Kota dolarsa
        SentimentRateLimitError, 5xx/timeout/ağ hatasında SentimentTransientError,
        geçersiz yanıt gibi kalıcı hatalarda SentimentError fırlatılır.
        """
        ...


class UnavailableProvider:
    """API anahtarı yokken kullanılır: her analiz başarısız olur, yorumlar 'failed' kalır."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def analyze(self, text: str) -> SentimentResult:
        raise SentimentError(self.reason)

    def analyze_batch(self, items: list[tuple[int, str]]) -> dict[int, SentimentResult]:
        raise SentimentError(self.reason)
