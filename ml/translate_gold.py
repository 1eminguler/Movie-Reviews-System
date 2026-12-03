"""Türkçe değerlendirme seti: gold 300'den 100 yorumun makine çevirisi (translate-test).

Kullanım (ml/ klasöründe): python -m translate_gold [--force] [--gold data/gold_300.csv]
    [--output data/turkish_eval.csv]

- gold_300.csv'den sınıf oranları korunarak (büyük kalan yöntemi) random_state=42 ile 100 yorum
  seçilir; etiket gold'dan aynen gelir. Çıktı: id, review_text (Türkçe), label, source_text_len
  (özgün İngilizce metnin karakter sayısı).
- Çeviri: backend/.env'deki GOOGLE_API_KEY ile Gemini (model: GEMINI_MODEL); anahtar yoksa ya da
  429 gelirse GROQ_API_KEY ile Groq. Anahtarlar yazdırılmaz.
- İstekler 5 yorumluk gruplar halinde, aralarında kısa beklemeyle gider; her gruptan sonra ilerleme
  data/turkish_eval.progress.json'a yazılır, yarıda kalırsa tekrar çalıştırınca kaldığı yerden
  devam eder. Çıktı zaten 100 satırsa çeviri yapılmaz (--force ile baştan).
"""

import argparse
import csv
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotenv import dotenv_values

from annotation_io import DATA_DIR, LABELS, ML_DIR

GOLD_CSV = DATA_DIR / "gold_300.csv"
OUTPUT_CSV = DATA_DIR / "turkish_eval.csv"
BACKEND_ENV = ML_DIR.parent / "backend" / ".env"
COLUMNS = ("id", "review_text", "label", "source_text_len")

SAMPLE_SIZE = 100
RANDOM_STATE = 42
GROUP_SIZE = 5
GROUP_PAUSE_SECONDS = 4.0
REQUEST_TIMEOUT_SECONDS = 180
USER_AGENT = "movie-reviews-ml/1.0"
TRANSIENT_RETRY_DELAYS = (5.0, 15.0)
RATE_LIMIT_RETRIES = 5
RATE_LIMIT_DEFAULT_WAIT = 30.0

# backend/app/core/config.py varsayılanları; backend/.env'deki değer önceliklidir.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"

TRANSLATION_INSTRUCTION = """Sen bir çevirmensin. Sana [{"id": ..., "text": ...}] biçiminde
İngilizce film yorumları verilir. Her yorumu doğal, akıcı Türkçeye çevir.
- Yazarın duygu tonunu, ironisini, alayını, argosunu ve vurgularını koru;
  yumuşatma ya da sertleştirme.
- Hiçbir şey ekleme, açıklama ya da not yazma; özetleme ya da kısaltma yapma.
- Film adları, kişi adları ve alıntılanan özgün replikler gerekiyorsa olduğu gibi kalabilir.
- Her yorumun id'sini aynen koru ve her yorum için tam bir çeviri döndür."""

GEMINI_OUTPUT = (
    'Yanıt olarak SADECE şu JSON listesini döndür: [{"id": id (aynen), "text": "çeviri"}]'
)
GROQ_OUTPUT = (
    "Yanıt olarak SADECE şu JSON nesnesini döndür: "
    '{"translations": [{"id": id (aynen), "text": "çeviri"}]}'
)


@dataclass(frozen=True)
class GoldRow:
    id: int
    label: str
    review_text: str


def read_gold(path: Path) -> list[GoldRow]:
    """Etiketi geçerli satırlar (çözülmemiş/boş etiketler hariç)."""
    with open(path, encoding="utf-8", newline="") as f:
        return [
            GoldRow(int(r["id"]), r["label"].strip(), r["review_text"])
            for r in csv.DictReader(f)
            if (r.get("label") or "").strip() in LABELS
        ]


def class_quotas(counts: dict[str, int], n: int) -> dict[str, int]:
    """Sınıf oranlarını koruyan kotalar (büyük kalan yöntemi; eşitlikte LABELS sırası)."""
    total = sum(counts.values())
    if n > total:
        raise ValueError(f"{n} yorum istendi, gold'da {total} var")
    exact = {label: n * counts.get(label, 0) / total for label in LABELS}
    quotas = {label: int(value) for label, value in exact.items()}
    by_remainder = sorted(LABELS, key=lambda label: -(exact[label] - quotas[label]))
    for label in by_remainder[: n - sum(quotas.values())]:
        quotas[label] += 1
    return quotas


def select_sample(
    rows: Sequence[GoldRow], n: int = SAMPLE_SIZE, random_state: int = RANDOM_STATE
) -> list[GoldRow]:
    """Sınıf bazında tabakalı, deterministik örneklem; id'ye göre sıralı döner."""
    by_label = {
        label: sorted((r for r in rows if r.label == label), key=lambda r: r.id) for label in LABELS
    }
    quotas = class_quotas({label: len(group) for label, group in by_label.items()}, n)
    rng = random.Random(random_state)
    chosen = [row for label in LABELS for row in rng.sample(by_label[label], quotas[label])]
    return sorted(chosen, key=lambda r: r.id)


# --- Çeviri sağlayıcıları ---------------------------------------------------------------


class TranslationError(Exception):
    """Kalıcı hata (geçersiz yanıt, 4xx)."""


class TransientError(TranslationError):
    """Geçici hata (5xx, 408, timeout, ağ)."""


class RateLimitedError(TranslationError):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


PostJson = Callable[[str, dict, dict[str, str]], dict]


def http_post_json(url: str, body: dict, headers: dict[str, str]) -> dict:
    """JSON POST; hata mesajlarına başlık ya da gövde yazılmaz (anahtar sızmasın)."""
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        # Varsayılan "Python-urllib" User-Agent'ı Groq'un önündeki Cloudflare 403 ile reddediyor.
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT, **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            retry_after = exc.headers.get("retry-after") if exc.headers else None
            try:
                wait = float(retry_after) if retry_after else None
            except ValueError:
                wait = None
            raise RateLimitedError("HTTP 429", wait) from None
        if exc.code in (408, 500, 502, 503, 504):
            raise TransientError(f"HTTP {exc.code}") from None
        raise TranslationError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise TransientError(f"ağ hatası: {type(exc).__name__}") from None
    except json.JSONDecodeError:
        raise TranslationError("yanıt JSON değil") from None


def parse_translations(payload: object, ids: Sequence[int]) -> dict[int, str]:
    """[{"id", "text"}] ya da {"translations": [...]}; istenmeyen, boş ya da çift id'ler atlanır."""
    if isinstance(payload, dict):
        payload = payload.get("translations")
    if not isinstance(payload, list):
        raise TranslationError("çeviri listesi dönmedi")
    wanted = set(ids)
    seen = Counter(item.get("id") for item in payload if isinstance(item, dict))
    result: dict[int, str] = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        review_id, text = item.get("id"), item.get("text")
        if (
            isinstance(review_id, int)
            and review_id in wanted
            and seen[review_id] == 1
            and isinstance(text, str)
            and text.strip()
        ):
            result[review_id] = text.strip()
    return result


class Translator(Protocol):
    name: str

    def translate(self, items: list[tuple[int, str]]) -> dict[int, str]: ...


def items_json(items: list[tuple[int, str]]) -> str:
    return json.dumps([{"id": i, "text": t} for i, t in items], ensure_ascii=False)


class GeminiTranslator:
    name = "gemini"
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key: str, model: str, post: PostJson = http_post_json) -> None:
        self._api_key = api_key
        self.model = model
        self._post = post

    def translate(self, items: list[tuple[int, str]]) -> dict[int, str]:
        body = {
            "systemInstruction": {
                "parts": [{"text": f"{TRANSLATION_INSTRUCTION}\n{GEMINI_OUTPUT}"}]
            },
            "contents": [{"role": "user", "parts": [{"text": items_json(items)}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseSchema": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {"id": {"type": "INTEGER"}, "text": {"type": "STRING"}},
                        "required": ["id", "text"],
                    },
                },
            },
        }
        response = self._post(
            self.URL.format(model=self.model), body, {"x-goog-api-key": self._api_key}
        )
        try:
            text = response["candidates"][0]["content"]["parts"][0]["text"]
            return parse_translations(json.loads(text), [i for i, _ in items])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise TranslationError("Gemini geçersiz yanıt döndürdü") from exc


class GroqTranslator:
    name = "groq"
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str, post: PostJson = http_post_json) -> None:
        self._api_key = api_key
        self.model = model
        self._post = post

    def translate(self, items: list[tuple[int, str]]) -> dict[int, str]:
        body: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": f"{TRANSLATION_INSTRUCTION}\n{GROQ_OUTPUT}"},
                {"role": "user", "content": items_json(items)},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        if self.model.startswith("qwen/qwen3"):
            body["reasoning_effort"] = "none"
        response = self._post(self.URL, body, {"Authorization": f"Bearer {self._api_key}"})
        try:
            text = response["choices"][0]["message"]["content"]
            return parse_translations(json.loads(text), [i for i, _ in items])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise TranslationError("Groq geçersiz yanıt döndürdü") from exc


def build_translators(env: dict[str, str | None]) -> list[Translator]:
    translators: list[Translator] = []
    if env.get("GOOGLE_API_KEY"):
        model = env.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        translators.append(GeminiTranslator(env["GOOGLE_API_KEY"], model))
    if env.get("GROQ_API_KEY"):
        model = env.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL
        translators.append(GroqTranslator(env["GROQ_API_KEY"], model))
    return translators


def load_env() -> dict[str, str | None]:
    keys = ("GOOGLE_API_KEY", "GEMINI_MODEL", "GROQ_API_KEY", "GROQ_MODEL")
    file_values = dotenv_values(BACKEND_ENV) if BACKEND_ENV.exists() else {}
    return {key: os.environ.get(key) or file_values.get(key) for key in keys}


# --- İlerleme ve çalıştırma ------------------------------------------------------------


def progress_path_for(output: Path) -> Path:
    return output.with_name(f"{output.stem}.progress.json")


def load_progress(path: Path, ids: Sequence[int]) -> tuple[dict[int, str], dict[int, str]]:
    """(çeviriler, hangi sağlayıcı) — yalnızca bu örneklemdeki id'ler."""
    if not path.exists():
        return {}, {}
    data = json.loads(path.read_text(encoding="utf-8"))
    wanted = set(ids)
    translations = {int(k): v for k, v in data.get("translations", {}).items() if int(k) in wanted}
    providers = {int(k): v for k, v in data.get("providers", {}).items() if int(k) in translations}
    return translations, providers


def save_progress(path: Path, translations: dict[int, str], providers: dict[int, str]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            {
                "translations": {str(k): v for k, v in sorted(translations.items())},
                "providers": {str(k): v for k, v in sorted(providers.items())},
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    tmp.replace(path)


def translate_group(
    items: list[tuple[int, str]],
    active: list[Translator],
    sleep: Callable[[float], None],
    log: Callable[[str], None],
) -> tuple[str, dict[int, str]]:
    """(sağlayıcı adı, çeviriler). 429 alan sağlayıcı yedek varsa çalıştırma boyunca devre dışı
    kalır; sonuncusunsa beklenip yeniden denenir. Geçici hata kısa beklemeyle yeniden denenir."""
    index = 0
    while index < len(active):
        translator = active[index]
        has_next = index + 1 < len(active)
        transient_attempt = rate_attempt = 0
        while True:
            try:
                return translator.name, translator.translate(items)
            except RateLimitedError as exc:
                if has_next:
                    log(
                        f"{translator.name}: kota doldu (429); {active[index + 1].name}'a geçiliyor"
                    )
                    active.pop(index)
                    break
                if rate_attempt == RATE_LIMIT_RETRIES:
                    raise
                wait = exc.retry_after or RATE_LIMIT_DEFAULT_WAIT
                rate_attempt += 1
                log(f"{translator.name}: kota doldu (429); {wait:.0f} sn bekleniyor")
                sleep(wait)
            except TransientError as exc:
                if transient_attempt < len(TRANSIENT_RETRY_DELAYS):
                    delay = TRANSIENT_RETRY_DELAYS[transient_attempt]
                    transient_attempt += 1
                    log(f"{translator.name}: geçici hata ({exc}); {delay:.0f} sn sonra yeniden")
                    sleep(delay)
                    continue
                if not has_next:
                    raise
                log(f"{translator.name}: geçici hata sürüyor; bu grup için sonraki sağlayıcı")
                index += 1
                break
            except TranslationError as exc:
                if not has_next:
                    raise
                log(f"{translator.name}: {exc}; bu grup için sonraki sağlayıcı")
                index += 1
                break
    raise TranslationError("kullanılabilir çeviri sağlayıcısı kalmadı")


def translate_sample(
    sample: Sequence[GoldRow],
    translators: list[Translator],
    progress_path: Path,
    sleep: Callable[[float], None] | None = None,
    log: Callable[[str], None] = print,
    group_size: int = GROUP_SIZE,
    pause: float = GROUP_PAUSE_SECONDS,
) -> tuple[dict[int, str], dict[int, str]]:
    """Eksik çevirileri gruplar halinde tamamlar; her gruptan sonra ilerlemeyi kaydeder."""
    sleep = sleep or time.sleep
    translations, providers = load_progress(progress_path, [r.id for r in sample])
    if translations:
        log(f"Kaldığı yerden devam: {len(translations)}/{len(sample)} çeviri hazır")
    pending = [r for r in sample if r.id not in translations]
    groups = [pending[i : i + group_size] for i in range(0, len(pending), group_size)]
    active = list(translators)
    for number, group in enumerate(groups, start=1):
        if number > 1 and pause > 0:
            sleep(pause)
        name, result = translate_group([(r.id, r.review_text) for r in group], active, sleep, log)
        translations.update(result)
        providers.update(dict.fromkeys(result, name))
        save_progress(progress_path, translations, providers)
        missing = [r.id for r in group if r.id not in result]
        note = f"; yanıtta olmayan: {missing}" if missing else ""
        log(f"[grup {number}/{len(groups)}] {name}: {len(result)}/{len(group)} çeviri{note}")
    return translations, providers


def write_output(path: Path, sample: Sequence[GoldRow], translations: dict[int, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in sample:
            writer.writerow([row.id, translations[row.id], row.label, len(row.review_text)])


def count_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with open(path, encoding="utf-8", newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def main(argv: Sequence[str] | None = None, translators: list[Translator] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gold", type=Path, default=GOLD_CSV)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--force", action="store_true", help="var olan çeviriyi baştan üret")
    args = parser.parse_args(argv)

    progress_path = progress_path_for(args.output)
    if args.force:
        progress_path.unlink(missing_ok=True)
    elif count_rows(args.output) == SAMPLE_SIZE:
        print(f"{args.output} zaten {SAMPLE_SIZE} satır; çeviri yapılmadı (yeniden: --force)")
        return 0

    if not args.gold.exists():
        print(f"{args.gold} yok; önce: python -m agreement")
        return 1
    sample = select_sample(read_gold(args.gold))
    if translators is None:
        translators = build_translators(load_env())
        if not any(t.name == "gemini" for t in translators):
            print("GOOGLE_API_KEY yok; Groq kullanılacak")
    if not translators:
        print("Çeviri için GOOGLE_API_KEY ya da GROQ_API_KEY gerekli (backend/.env)")
        return 1
    label_counts = ", ".join(f"{k}: {v}" for k, v in Counter(r.label for r in sample).items())
    chain = " → ".join(t.name for t in translators)
    print(f"{len(sample)} yorum ({label_counts}); sağlayıcılar: {chain}")

    try:
        translations, providers = translate_sample(sample, translators, progress_path)
    except TranslationError as exc:
        print(f"Durduruldu ({exc}); ilerleme {progress_path} dosyasında, tekrar çalıştırınca sürer")
        return 2
    missing = [r.id for r in sample if r.id not in translations]
    if missing:
        print(f"{len(missing)} yorum çevrilemedi (ör. {missing[:5]}); tekrar çalıştırınca denenir")
        return 2

    write_output(args.output, sample, translations)
    progress_path.unlink(missing_ok=True)
    print(f"Yazıldı: {args.output} ({len(sample)} satır; {dict(Counter(providers.values()))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
