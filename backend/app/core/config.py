from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8")

    DATABASE_URL: str
    TEST_DATABASE_URL: str | None = None
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    SENTIMENT_PROVIDER: Literal["gemini", "local_xlmr", "local_tfidf"] = "gemini"
    GOOGLE_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_TIMEOUT_SECONDS: float = 10
    GEMINI_BATCH_TIMEOUT_SECONDS: float = 60
    GROQ_API_KEY: SecretStr | None = None
    GROQ_MODEL: str = "qwen/qwen3.8-27b"
    GROQ_TIMEOUT_SECONDS: float = 30
    # Birincil sağlayıcı kota (429) ya da geçici hata verince sırayla denenecek yedekler (JSON liste)
    SENTIMENT_FALLBACK_PROVIDERS: list[Literal["groq", "local_xlmr", "local_tfidf"]] = []
    # Göreli yollar backend/ klasörüne göredir (çalışma dizininden bağımsız).
    LOCAL_XLMR_MODEL_DIR: str = "../ml/models/xlmr"
    LOCAL_TFIDF_MODEL_PATH: str = "../ml/models/tfidf_lr.joblib"
    LOCAL_MODEL_BATCH_SIZE: int = Field(default=16, ge=1)
    # Bayesian ağırlıklı sıralamada m: ortalamaya bu kadar yorumluk 'genel ortalama' eklenir
    WEIGHTED_RATING_MIN_REVIEWS: int = Field(default=5, ge=0)
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]


def resolve_backend_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (BACKEND_DIR / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
