import importlib.util
import logging
from functools import lru_cache

from google import genai
from google.genai import types

from app.core.config import Settings, get_settings, resolve_backend_path
from app.services.sentiment.base import SentimentProvider, UnavailableProvider
from app.services.sentiment.fallback import FallbackProvider
from app.services.sentiment.gemini import GeminiProvider
from app.services.sentiment.groq import GroqProvider, build_groq_client, default_reasoning_effort
from app.services.sentiment.local import LocalTfidfProvider, LocalXlmrProvider

logger = logging.getLogger(__name__)

# Yerel yedeklerin çalışması için gereken paketler (requirements-local-model.txt)
LOCAL_PACKAGES = {"local_xlmr": ("torch", "transformers"), "local_tfidf": ("joblib", "sklearn")}


def build_http_options(settings: Settings) -> types.HttpOptions:
    # SDK'nın kendi yeniden denemesi kapalı (attempts=1): tek yorumda hata 'failed' olur,
    # toplu işleyici kendi üstel beklemesini yapar; iki katman üst üste binip beklemeyi katlamaz.
    return types.HttpOptions(
        timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000),
        retry_options=types.HttpRetryOptions(attempts=1),
    )


def build_sentiment_provider(settings: Settings) -> SentimentProvider:
    """SENTIMENT_PROVIDER'a göre birincil sağlayıcı; yedek tanımlıysa FallbackProvider ile sarılır."""
    primary = build_primary_provider(settings)
    fallbacks: list[tuple[str, SentimentProvider]] = []
    for name in settings.SENTIMENT_FALLBACK_PROVIDERS:
        if name == settings.SENTIMENT_PROVIDER or name in (n for n, _ in fallbacks):
            logger.warning("Yedek sağlayıcı %s zincirde zaten var; atlandı", name)
            continue
        provider, reason = build_fallback_provider(name, settings)
        if provider is None:
            logger.warning("Yedek sağlayıcı %s kurulamadı (%s); atlandı", name, reason)
            continue
        fallbacks.append((name, provider))
    if not fallbacks:
        return primary
    return FallbackProvider((settings.SENTIMENT_PROVIDER, primary), fallbacks)


def describe_provider_chain(provider: SentimentProvider, settings: Settings) -> str:
    if isinstance(provider, FallbackProvider):
        return " → ".join(provider.chain)
    return settings.SENTIMENT_PROVIDER


def build_primary_provider(settings: Settings) -> SentimentProvider:
    if settings.SENTIMENT_PROVIDER == "local_xlmr":
        return LocalXlmrProvider(
            resolve_backend_path(settings.LOCAL_XLMR_MODEL_DIR), settings.LOCAL_MODEL_BATCH_SIZE
        )
    if settings.SENTIMENT_PROVIDER == "local_tfidf":
        return LocalTfidfProvider(
            resolve_backend_path(settings.LOCAL_TFIDF_MODEL_PATH), settings.LOCAL_MODEL_BATCH_SIZE
        )
    return build_gemini_provider(settings)


def build_groq_provider(settings: Settings) -> GroqProvider | None:
    if not settings.GROQ_API_KEY or not settings.GROQ_API_KEY.get_secret_value():
        return None
    return GroqProvider(
        client=build_groq_client(
            settings.GROQ_API_KEY.get_secret_value(), settings.GROQ_TIMEOUT_SECONDS
        ),
        model=settings.GROQ_MODEL,
        reasoning_effort=default_reasoning_effort(settings.GROQ_MODEL),
    )


def build_fallback_provider(
    name: str, settings: Settings
) -> tuple[SentimentProvider | None, str | None]:
    """(sağlayıcı, kurulamama nedeni). Yerel modeller burada yüklenmez; dosya ve paket denetlenir."""
    if name == "groq":
        provider = build_groq_provider(settings)
        return (provider, None) if provider else (None, "GROQ_API_KEY tanımlı değil")
    missing = [p for p in LOCAL_PACKAGES[name] if importlib.util.find_spec(p) is None]
    if missing:
        return None, f"paket kurulu değil: {', '.join(missing)}"
    if name == "local_xlmr":
        path = resolve_backend_path(settings.LOCAL_XLMR_MODEL_DIR)
        if not (path / "config.json").is_file():
            return None, f"model yok: {path}"
        return LocalXlmrProvider(path, settings.LOCAL_MODEL_BATCH_SIZE), None
    path = resolve_backend_path(settings.LOCAL_TFIDF_MODEL_PATH)
    if not path.is_file():
        return None, f"model yok: {path}"
    return LocalTfidfProvider(path, settings.LOCAL_MODEL_BATCH_SIZE), None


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
