from functools import lru_cache

from google import genai
from google.genai import types

from app.core.config import Settings, get_settings, resolve_backend_path
from app.services.sentiment.base import SentimentProvider, UnavailableProvider
from app.services.sentiment.gemini import GeminiProvider
from app.services.sentiment.local import LocalTfidfProvider, LocalXlmrProvider


def build_http_options(settings: Settings) -> types.HttpOptions:
    # SDK'nın kendi yeniden denemesi kapalı (attempts=1): tek yorumda hata 'failed' olur,
    # toplu işleyici kendi üstel beklemesini yapar; iki katman üst üste binip beklemeyi katlamaz.
    return types.HttpOptions(
        timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000),
        retry_options=types.HttpRetryOptions(attempts=1),
    )


def build_sentiment_provider(settings: Settings) -> SentimentProvider:
    if settings.SENTIMENT_PROVIDER == "local_xlmr":
        return LocalXlmrProvider(
            resolve_backend_path(settings.LOCAL_XLMR_MODEL_DIR), settings.LOCAL_MODEL_BATCH_SIZE
        )
    if settings.SENTIMENT_PROVIDER == "local_tfidf":
        return LocalTfidfProvider(
            resolve_backend_path(settings.LOCAL_TFIDF_MODEL_PATH), settings.LOCAL_MODEL_BATCH_SIZE
        )
    return build_gemini_provider(settings)


def build_gemini_provider(settings: Settings) -> SentimentProvider:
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
