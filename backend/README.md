# backend/ — API ve duygu analizi

FastAPI tabanlı REST API: kimlik doğrulama, filmler, yorumlar, profiller ve listeler; yorum
metinlerinin duygu analizi (Gemini, yedek olarak Groq, isteğe bağlı yerel model).

- **Canlı:** https://movie-reviews-api-qbai.onrender.com (API belgesi: [`/docs`](https://movie-reviews-api-qbai.onrender.com/docs))
- **Şema:** `db/database/schema.sql` tek doğru kaynaktır ([db/README.md](../db/README.md)). Backend
  tablo oluşturmaz; SQLAlchemy modelleri şemaya birebir uyar (`tests/integration/test_schema_sync.py`
  denetler).

## İçindekiler

1. [Kurulum](#kurulum)
2. [Ortam değişkenleri](#ortam-değişkenleri)
3. [Çalıştırma](#çalıştırma)
4. [API uç noktaları](#api-uç-noktaları)
5. [Duygu analizi](#duygu-analizi)
6. [Yerel model (isteğe bağlı)](#yerel-model-isteğe-bağlı)
7. [Testler](#testler)
8. [Yayın (Render)](#yayın-render)
9. [Klasör yapısı](#klasör-yapısı)

## Kurulum

Python **3.10** ve çalışan bir PostgreSQL gerekir (veritabanı kurulumu: [db/README.md](../db/README.md#kurulum)).

```powershell
cd backend
py -3.10 -m venv venv                 # macOS / Linux: python3.10 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env                # macOS / Linux: cp .env.example .env
```

Ardından `.env` içindeki değerleri doldurun (aşağıdaki tablo).

> **Komutları modül olarak çalıştırın:** `python -m pytest`, `python -m uvicorn ...` gibi. Bazı
> Windows makinelerinde uygulama denetimi venv içindeki `.exe`'leri (`pytest.exe`, `uvicorn.exe`)
> engelleyebiliyor; `python -m` her ortamda çalışır. Aşağıda `python`, venv'in Python'u demektir
> (Windows'ta `venv\Scripts\python.exe`).

## Ortam değişkenleri

Ayarlar `backend/.env` dosyasından (ya da ortam değişkenlerinden) Pydantic Settings ile okunur;
tanımı `app/core/config.py`. `.env` depoya eklenmez.

| Değişken | Zorunlu | Varsayılan | Açıklama |
|---|---|---|---|
| `DATABASE_URL` | evet | — | `postgresql+psycopg://kullanici:parola@localhost:5432/movie_reviews` |
| `TEST_DATABASE_URL` | testler için | boş | Entegrasyon testlerinin bağlandığı **ayrı** veritabanı; boşsa bu testler atlanır |
| `SECRET_KEY` | evet | — | JWT imzası; uzun ve rastgele bir değer (örn. `python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | hayır | `60` | Giriş token'ının geçerlilik süresi |
| `SENTIMENT_PROVIDER` | hayır | `gemini` | Birincil duygu sağlayıcısı: `gemini`, `local_xlmr`, `local_tfidf` |
| `GOOGLE_API_KEY` | Gemini için | boş | Gemini anahtarı; boşsa yorumlar kaydedilir ama analiz edilmez |
| `GEMINI_MODEL` | hayır | `gemini-3.5-flash-lite` | Kullanılan Gemini modeli |
| `GEMINI_TIMEOUT_SECONDS` | hayır | `10` | Tek yorum isteği zaman aşımı |
| `GEMINI_BATCH_TIMEOUT_SECONDS` | hayır | `60` | Toplu istek zaman aşımı |
| `SENTIMENT_FALLBACK_PROVIDERS` | hayır | `[]` | Yedek zincir, JSON liste: `groq`, `local_xlmr`, `local_tfidf` (örn. `["groq"]`) |
| `GROQ_API_KEY` | yedekte `groq` varsa | boş | Groq anahtarı ([console.groq.com/keys](https://console.groq.com/keys)) |
| `GROQ_MODEL` | hayır | `qwen/qwen3.8-27b` | Groq modeli |
| `GROQ_TIMEOUT_SECONDS` | hayır | `30` | Groq istek zaman aşımı |
| `WEIGHTED_RATING_MIN_REVIEWS` | hayır | `5` | Ağırlıklı sıralamadaki `m` (bkz. `sort=weighted_rating`) |
| `CORS_ORIGINS` | hayır | `["http://localhost:5173"]` | İzin verilen frontend adresleri, JSON liste |
| `LOCAL_XLMR_MODEL_DIR` | yerel model için | `../ml/models/xlmr` | XLM-R model klasörü (göreli yol `backend/`'e göre) |
| `LOCAL_TFIDF_MODEL_PATH` | yerel model için | `../ml/models/tfidf_lr.joblib` | TF-IDF modeli |
| `LOCAL_MODEL_BATCH_SIZE` | hayır | `16` | Yerel modelin CPU'da tek seferde işlediği yorum sayısı |

## Çalıştırma

```powershell
python -m uvicorn app.main:app --reload
```

| Adres | Ne gösterir |
|---|---|
| `http://localhost:8000/health` | Sunucu ayakta mı (`{"status": "ok"}`) |
| `http://localhost:8000/health/db` | Veritabanı bağlantısı (`{"database": "ok"}`, değilse 503) |
| `http://localhost:8000/docs` | Swagger arayüzü: tüm uçlar ve şemalar; **Authorize** ile giriş yapılıp korumalı uçlar denenebilir |

## API uç noktaları

Yanıt şekilleri frontend'deki `frontend/src/types.ts` ile birebir aynıdır; bir uçta değişiklik
yapılırsa frontend'e haber verilir. 🔒 = `Authorization: Bearer <token>` gerekir.

**Kimlik doğrulama ve kullanıcılar**

| Metot | Yol | Açıklama |
|---|---|---|
| POST | `/auth/register` | Kayıt → 201 `User`; kullanıcı adı ya da e-posta alınmışsa 409 (kullanıcı adı büyük/küçük harf duyarsız) |
| POST | `/auth/login` | OAuth2 form (`username`, `password`) → bearer token |
| GET | `/users/me` 🔒 | Giriş yapan kullanıcı (e-posta dahil) |
| PATCH | `/users/me` 🔒 | `username`, `display_name`, `bio` (yalnızca gönderilenler değişir) |
| PUT / DELETE | `/users/me/avatar` 🔒 | Profil fotoğrafı yükle (`multipart`, alan `file`; JPEG/PNG/WebP, en fazla 2 MB) / sil |
| GET | `/users/me/reviews` 🔒 | Kendi yorumları, film bilgisiyle |
| GET | `/users/{username}` | Herkese açık profil (e-posta içermez) |
| GET | `/users/{username}/reviews` | Kullanıcının yorumları, film bilgisiyle |
| GET | `/users/{username}/avatar` | Profil fotoğrafı (görsel) |

**Filmler**

| Metot | Yol | Açıklama |
|---|---|---|
| GET | `/movies` | Sayfalı liste. Filtreler: `search`, `genre_id`, `director_id`, `year_min/max`, `runtime_min/max`, `certification`, `language`. Sıralama `sort`: `avg_rating` (varsayılan), `review_count`, `release_date`, `title`, `weighted_rating`; `order`: `asc` / `desc`. Sayfa: `page`, `page_size` (1–100) |
| GET | `/movies/{id}` | Film detayı |
| GET | `/genres` | Türler |
| GET | `/directors?search=&limit=` | Yönetmen arama (limit 1–50) |

**Yorumlar**

| Metot | Yol | Açıklama |
|---|---|---|
| POST | `/movies/{id}/reviews` 🔒 | Puan (1–5, zorunlu) + isteğe bağlı metin; aynı filme ikinci yorum 409 |
| GET | `/movies/{id}/reviews` | Filmin yorumları, en yeni önce |
| GET / PATCH / DELETE | `/movies/{id}/reviews/me` 🔒 | Kendi yorumunu gör / düzenle / sil |
| GET | `/movies/{id}/sentiment-summary` | `{positive, neutral, negative, pending}` sayıları |

**Listeler**

| Metot | Yol | Açıklama |
|---|---|---|
| GET | `/users/{username}/lists` | Kullanıcının listeleri; başkası yalnızca herkese açık olanları, sahibi hepsini görür |
| GET | `/lists/{id}` | Liste ve filmleri; gizli liste sahibi dışındakilere 404 |
| POST | `/lists` 🔒 | Yeni liste (`name`, `description`, `visibility`) |
| PATCH / DELETE | `/lists/{id}` 🔒 | Düzenle / sil (hazır `watched` ve `watchlist` silinemez, yalnızca görünürlüğü değişir) |
| POST | `/lists/{id}/items` 🔒 | Listeye film ekle (`movie_id`) |
| DELETE | `/lists/{id}/items/{movie_id}` 🔒 | Listeden film çıkar |
| GET | `/movies/{id}/my-lists` 🔒 | Kullanıcının listeleri ve bu filmin her birinde olup olmadığı |

**Hata biçimi:** `detail` her zaman bir metindir. Doğrulama hatalarında (422)
`{"detail": "<alan>: <Türkçe mesaj>", "errors": [...]}` döner (`app/core/errors.py`).
Başkasına ait ya da gizli kaynaklara erişim 403 değil **404** döner (varlığı anlaşılmasın).

## Duygu analizi

- Analiz **yalnızca yorum metnine** uygulanır ve **puandan bağımsızdır**: 2 puanlı ama olumlu
  yazılmış bir yorum `positive` etiketi alır.
- Etiketler: `positive`, `neutral`, `negative` + 0–1 arası güven skoru.
- Durum (`sentiment_status`):

  | Durum | Anlamı |
  |---|---|
  | `pending` | Metinli yorum kaydedildi, analiz bekliyor (metin değişince de bu duruma döner) |
  | `done` | Analiz tamamlandı, etiket ve skor yazıldı |
  | `failed` | Sağlayıcı kalıcı bir hata verdi (geçersiz yanıt ya da 4xx) |
  | `skipped` | Metinsiz yorum; analiz edilecek bir şey yok |

  `pending` ve `skipped` durumlarını veritabanı trigger'ı ayarlar; backend yalnızca `done` ya da
  `failed` yazar.
- **Akış:** `POST` ya da metni değiştiren `PATCH` yanıtı hemen `pending` olarak döner; analiz
  yanıttan sonra arka planda yapılır ve birkaç saniye içinde `done` olur.
- **Yedek zincir:** birincil sağlayıcı kota (429) ya da geçici hata (5xx, zaman aşımı, ağ) verirse
  `SENTIMENT_FALLBACK_PROVIDERS` sırasıyla denenir (örn. Gemini → Groq). Kalıcı hatada yedeğe
  geçilmez. Gemini ve Groq aynı prompt'u ve yanıt doğrulamasını kullanır
  (`app/services/sentiment/llm.py`).
- **Toplu analiz:** bekleyen (`pending`) yorumları popüler filmlerden başlayarak işler.

  ```powershell
  python -m app.scripts.analyze_pending --limit 500 --batch-size 10
  python -m app.scripts.analyze_pending --dry-run          # yalnızca seçimi göster
  python -m app.scripts.analyze_pending --retry-failed     # failed yorumları da yeniden dene
  ```

  Diğer seçenekler: `--movie-id`, `--sleep` (istekler arası bekleme; Gemini'de varsayılan 4 sn,
  yerel modelde 0). Çıkış kodları: `0` tamamlandı, `1` yapılandırma hatası, `2` Gemini kotası
  doldu, `3` üst üste geçici hatalar, `130` Ctrl+C. Kaldığı yer ayrıca tutulmaz; tekrar
  çalıştırınca `pending` yorumlardan devam eder.

## Yerel model (isteğe bağlı)

`ml/` klasöründe eğitilen modeller Gemini yerine (ya da yedek olarak) kullanılabilir. İnternet
ve API anahtarı gerekmez, CPU'da çalışır. Modellerin eğitimi ve değerlendirme sonuçları:
[ml/README.md](../ml/README.md).

1. Model dosyalarını yerleştirin (depoda yoktur): XLM-R → `ml/models/xlmr/`, TF-IDF →
   `ml/models/tfidf_lr.joblib`.
2. Ek paketleri backend venv'ine kurun (`requirements.txt`'te yoktur; CI ve Gemini modu
   bunlarsız çalışır):

   ```powershell
   python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
   python -m pip install -r requirements-local-model.txt
   ```

3. `.env`'de `SENTIMENT_PROVIDER=local_xlmr` (ya da `local_tfidf`) yapıp API'yi veya
   `analyze_pending`'i normal çalıştırın. Model ilk istekte bir kez yüklenir.

> XLM-R metin ön işlemesi `app/services/sentiment/xlmr_text.py` ve `ml/xlmr_text.py` içinde
> **aynı** kalmalıdır; `tests/test_xlmr_text.py` bunu denetler.

## Testler

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

- **Birim testleri** veritabanı ya da internet gerektirmez; dış servisler (Gemini, Groq) mock'lanır.
- **Entegrasyon testleri** (`tests/integration/`, `integration` işareti) `TEST_DATABASE_URL`
  ile verilen ayrı bir PostgreSQL veritabanına bağlanır. Bu veritabanına önce
  `db/database/schema.sql` yüklenmelidir (eski bir veritabanında `db/database/migrations/`
  dosyaları sırayla uygulanır). Her test kendi işlemi içinde çalışır ve sonunda geri alınır.
- Gerçek yerel modeli yükleyen duman testi varsayılan çalıştırmada hariçtir:
  `python -m pytest -m local_model`.
- CI (`.github/workflows/backend-ci.yml`) her PR'da şemayı sıfırdan bir PostgreSQL'e yükler,
  Ruff ve pytest'i çalıştırır; **hiçbir test atlanmamalıdır**.

## Yayın (Render)

Backend, depo kökündeki [`render.yaml`](../render.yaml) Blueprint'iyle Render'da yayındadır:
Frankfurt, ücretsiz plan, Python 3.10, sağlık kontrolü `/health`. `main` dalına birleşen her
değişiklik otomatik olarak yeniden yayınlanır.

| Değer | Nerede |
|---|---|
| `DATABASE_URL`, `GOOGLE_API_KEY`, `GROQ_API_KEY` | Render panelinde gizli ortam değişkeni (depoda yok) |
| `SECRET_KEY` | Render üretir (`generateValue`) |
| `SENTIMENT_PROVIDER=gemini`, `SENTIMENT_FALLBACK_PROVIDERS=["groq"]`, `CORS_ORIGINS` | `render.yaml` içinde |

- Yerel modeller ücretsiz planın belleğine sığmadığı için canlıda kullanılmaz.
- Ücretsiz servis 15 dakika boşta kalınca uyur; uyandıktan sonraki ilk istek ~50 saniye sürebilir.
- Veritabanı Neon'dadır (Frankfurt). Şema değişikliği gerektiren bir PR birleşince ilgili
  migration Neon'a da uygulanmalıdır ([db/README.md](../db/README.md)).

## Klasör yapısı

```
backend/
├── app/
│   ├── main.py              # FastAPI uygulaması, router'lar, CORS, /health
│   ├── api/                 # Uçlar: auth, users, movies, genres, directors, reviews, lists
│   ├── core/                # Ayarlar (config.py), güvenlik (JWT, bcrypt), hata biçimi
│   ├── db/                  # Veritabanı bağlantısı ve oturum
│   ├── models/              # SQLAlchemy modelleri (şemayla birebir)
│   ├── schemas/             # Pydantic istek/yanıt şemaları
│   ├── services/sentiment/  # Gemini, Groq, yerel model sağlayıcıları ve yedek zincir
│   └── scripts/             # analyze_pending (toplu duygu analizi)
├── tests/                   # Birim testleri; tests/integration/ gerçek PostgreSQL ister
├── requirements.txt         # Çalışma ve test bağımlılıkları
├── requirements-local-model.txt  # Yalnızca yerel model için (transformers vb.)
└── .env.example             # Ortam değişkenleri şablonu
```
