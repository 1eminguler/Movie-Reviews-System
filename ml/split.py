"""Film bazında train/validation bölmesi ve puan etiketi (yalnızca standart kütüphane).

train_xlmr.ipynb bu dosyanın içeriğini AYNEN taşır (tests/test_notebook.py denetler); TF-IDF ve
XLM-R aynı validation kümesiyle değerlendirilir.
"""

import hashlib

RANDOM_STATE = 42
VALIDATION_PERCENT = 10


def is_validation_movie(
    movie_id: int,
    random_state: int = RANDOM_STATE,
    validation_percent: int = VALIDATION_PERCENT,
) -> bool:
    """Filmin bölmesi yalnızca kendi id'sine ve tohuma bağlıdır.

    Veri seti büyüdüğünde (yeni Gemini etiketleri) mevcut filmler taraf değiştirmez; aynı veriyle
    her çalıştırma aynı bölmeyi verir.
    """
    digest = hashlib.sha256(f"{random_state}:{movie_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100 < validation_percent


def rating_label(rating: int) -> str:
    """Puandan türetilen etiket: 1-2 negative, 3 neutral, 4-5 positive."""
    if rating <= 2:
        return "negative"
    if rating == 3:
        return "neutral"
    return "positive"
