from functools import lru_cache

from google import genai
from google.genai import types

from app.core.config import Settings, get_settings
from app.services.sentiment.base import SentimentProvider, UnavailableProvider
from app.services.sentiment.gemini import GeminiProvider


def build_http_options(settings: Settings) -> types.HttpOptions:
    # SDK'nın kendi yeniden denemesi kapalı (attempts=1): tek yorumda hata 'failed' olur,
    # toplu işleyici kendi üstel beklemesini yapar; iki katman üst üste binip beklemeyi katlamaz.
    return types.HttpOptions(
        timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000),
        retry_options=types.HttpRetryOptions(attempts=1),
    )


def build_sentiment_provider(settings: Settings) -> SentimentProvider:
    if not settings.GOOGLE_API_KEY:
        return UnavailableProvider("GOOGLE_API_KEY tanımlı değil")
    http_options = build_http_options(settings)
    client = genai.Client(api_key=settings.GOOGLE_API_KEY, http_options=http_options)
    return GeminiProvider(
        client=client,
        model=settings.GEMINI_MODEL,
        timeout_ms=http_options.timeout,
        batch_timeout_ms=int(settings.GEMINI_BATCH_TIMEOUT_SECONDS * 1000),
    )


@lru_cache
def get_sentiment_provider() -> SentimentProvider:
    """FastAPI dependency; testlerde dependency_overrides ile değiştirilir."""
    return build_sentiment_provider(get_settings())
