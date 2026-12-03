# Movie Reviews System — Backend (CLAUDE.md)

Bu klasör (`backend/`) projenin **backend + API + duygu analizi** parçasıdır.
Detaylı adım adım faz planı: `backend/PLAN.md` (gerektiğinde oku).

## Tek doğru kaynak: `db/database/schema.sql`
- Şemanın sahibi **Zeliha**. Backend şemaya **uyar, şemayı değiştirmez**. Değişiklik gerekiyorsa Zeliha'ya iletilir.
- Kurallar ve örnek sorgular: `db/README.md`. Şüphede kalırsan önce bu iki dosyayı oku.
- **Alembic YOK.** Backend tablo oluşturmaz: `Base.metadata.create_all()` çağrılmaz. SQLAlchemy modelleri şemaya **birebir** uyar.

## Stack
- Python + **FastAPI**, SQLAlchemy 2.x, Pydantic
- DB sürücüsü: **psycopg 3** → `DATABASE_URL=postgresql+psycopg://...`, DB adı **`movie_reviews`**
- Auth: JWT (**PyJWT**) + bcrypt (**pwdlib[bcrypt]**); login formu için python-multipart. python-jose ve passlib KULLANILMAZ (bakımsız, bcrypt 5 ile uyumsuz).
- **PostgreSQL** — şema `db/database/schema.sql`, sahibi Zeliha
- Duygu analizi: **Google Gemini API**, resmi SDK **`google-genai`** (`google-generativeai` KULLANILMAZ, kullanımdan kaldırıldı). Model `GEMINI_MODEL` ayarından okunur, koda gömülmez.
- Yedek LLM: **Groq** (OpenAI uyumlu API, `httpx` ile; SDK yok), model `GROQ_MODEL` ayarından. Yalnızca yedek zincirde kullanılır (aşağıdaki "Yedek zincir" bölümü).
- İsteğe bağlı **yerel duygu modeli** (`ml/`'de eğitilen XLM-R ya da TF-IDF + LR): `SENTIMENT_PROVIDER` ayarıyla seçilir; aşağıdaki "Yerel duygu modeli" bölümü.
- Test: pytest + ruff (testler gerçek PostgreSQL'e karşı; trigger ve view'lar SQLite'ta yok)

## Çalışma kuralları
- Çalışma klasörü: `backend/`. Kodun tamamı burada.
- Her anlamlı adımda commit (`feat: ...`, `fix: ...`, `test: ...`). Doğrudan `main`'e push YOK — `feature/...` branch + Pull Request.
- `.env` asla commit edilmez (zaten `.gitignore`'da). Tüm secret'lar `.env`'den Pydantic Settings ile okunur.
- Kod production-ready ve sade; gereksiz yorum yok.
- TDD tercih: önce test, sonra kod. Dış servisler (Gemini, TMDB) testte **mock'lanır**.
- **Windows Uygulama Denetimi** venv içindeki `.exe`'leri (`pytest.exe`, `ruff.exe`, `uvicorn.exe`) engelliyor. Komutlar her zaman modül olarak çalıştırılır: `python -m pytest`, `python -m ruff check .`, `python -m uvicorn app.main:app`, `python -m app.scripts.<script>` (venv'in `python`'u ile, ör. `venv\Scripts\python.exe -m pytest`).

## Domain kuralları (kritik)
- **Puan (`rating`):** 1–5, zorunlu. **Yorum metni (`review_text`):** opsiyonel; **`NULL` ya da dolu metin**, asla boş/boşluktan ibaret string değil (DB CHECK reddeder). API'de gelen boş/boşluk metin `None`'a çevrilir.
- **Tek yorum kuralı:** `UNIQUE(user_id, movie_id)`. Aynı kullanıcı aynı filme ikinci kez yorum atarsa **409 Conflict**.
- **Duygu analizi YALNIZCA `review_text`'e** uygulanır ve **puandan BAĞIMSIZDIR**.
- **Sentiment etiketleri:** `positive` | `negative` | `neutral` (+ `sentiment_score` 0–1, NUMERIC(3,2)). Etiket kümesi **tek bir Enum**'da (`SentimentLabel`) tutulur; ileride 5'liye geçiş yalnızca bu Enum + prompt değişikliğiyle olmalı. `sentiment_label` ve `sentiment_score` **birlikte** dolu ya da birlikte `NULL`.
- **`sentiment_status`:** `pending` | `done` | `failed` | `skipped` (`SentimentStatus` Enum).
  - Metinsiz yorumu **trigger** otomatik `skipped` yapar; metinli yorum `pending` başlar.
  - Metin değişirse **trigger** eski sonucu siler ve `pending`'e çeker (metin silindiyse `skipped`).
  - Backend yalnızca duygu sağlayıcısının (Gemini ya da yerel model) sonucuna göre **`done`** (etiket + skor ile birlikte) veya **`failed`** yazar. `pending`/`skipped`'i backend elle yazmaz.
- **`movies.avg_rating` ve `movies.review_count` DB trigger'ı ile güncellenir. Backend bu kolonlara ASLA yazmaz.** Yorum yoksa `avg_rating = NULL`, `review_count = 0`.
- **Film listesi ve detayı `movie_details` view'ından okunur** (`genre_ids/genre_names`, `director_ids/director_names` dizileri; boşsa `{}`, `NULL` değil). Filtrelemede `EXISTS` kalıbı kullanılır (`db/README.md` → Örnek sorgular).
- `certification`: `G`, `PG`, `PG-13`, `R`, `NC-17` veya `NULL` (= belirtilmemiş).
- TMDB yorumları seed olarak DB'de var (sahte kullanıcılar, `password_hash = '!imported-no-login'` → bu hesaplarla giriş yapılamaz; login bu hash'te çökmemeli, 401 dönmeli). Yeni yorumlar kendi kullanıcılarımızdan. Film verisini `db/` (Zeliha) TMDB'den çeker, backend DB'den okur.
- Duygu analizi `SentimentProvider` arayüzü arkasındadır (`GeminiProvider`, `GroqProvider`, `LocalXlmrProvider`, `LocalTfidfProvider`); birincil tek ayar: `SENTIMENT_PROVIDER`, yedekler `SENTIMENT_FALLBACK_PROVIDERS`.

## Yedek zincir (PLAN 5.6)
- `SENTIMENT_FALLBACK_PROVIDERS` (JSON liste: `groq`, `local_xlmr`, `local_tfidf`; varsayılan `[]`). Ör. `.env`'de `SENTIMENT_FALLBACK_PROVIDERS=["groq"]` + `GROQ_API_KEY=...` → `gemini → groq`.
- Yalnızca **429 ve geçici hatalarda** (5xx/408/timeout/ağ) sıradakine geçilir; kalıcı hatada (geçersiz yanıt, 4xx) geçilmez. Hepsi başarısızsa **son hata türüyle** fırlatılır (`analyze_pending` exit kodları korunur).
- Birincil asla sessizce değişmez; kurulamayan yedek (anahtar/model/paket yok) başlangıçta uyarıyla atlanır. `analyze_pending` başta zinciri yazar.
- Prompt, kırpma ve yanıt doğrulaması Gemini ile ortak: `app/services/sentiment/llm.py`. Gemini'nin prompt'unu değiştirirsen Groq da etkilenir.
- Groq `response_format: json_object` ile çağrılır (strict JSON Schema bu modelde ara sıra `400 json_validate_failed` verdi). Ücretsiz katman 8K TPM: toplu istek token tahminine göre parçalara bölünür.
- Testler gerçek Groq'a çıkmaz: `httpx.MockTransport`; `conftest.py` `GROQ_API_KEY`'i ve yedek zinciri boşaltır.

## Yerel duygu modeli (isteğe bağlı, PLAN 5.5)
- `SENTIMENT_PROVIDER=gemini` (varsayılan) | `local_xlmr` | `local_tfidf`. Yerel modda `GOOGLE_API_KEY` gerekmez.
- Model dosyaları repoda yok (`ml/models/` `.gitignore`'da): XLM-R → `ml/models/xlmr/` (Colab'dan indirilen `xlmr.zip`, `ml/README.md` bölüm 4), TF-IDF → `ml/models/tfidf_lr.joblib` (`ml/` içinde `python -m train_baseline`). Yollar `LOCAL_XLMR_MODEL_DIR` / `LOCAL_TFIDF_MODEL_PATH` ile değişir (göreli yol = `backend/`'e göre).
- **torch/transformers `requirements.txt`'e EKLENMEZ** (CI ve Gemini modu bunlarsız çalışır; importlar lazy). Kurulum (backend venv'inde):
  ```powershell
  venv\Scripts\python.exe -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
  venv\Scripts\python.exe -m pip install -r requirements-local-model.txt
  ```
- Kullanım: `.env`'de `SENTIMENT_PROVIDER=local_xlmr`, sonra API'yi ya da toplu işleyiciyi normal çalıştır: `python -m app.scripts.analyze_pending --limit 500 --batch-size 32` (yerel modda `--sleep` varsayılanı 0; model yüklenemezse hiçbir yorum işlenmeden exit 1). Model ilk istekte bir kez yüklenir (XLM-R için birkaç saniye), CPU'da çalışır.
- XLM-R ön işleme `app/services/sentiment/xlmr_text.py`'dedir ve `ml/xlmr_text.py` ile **aynı** kalmalıdır (`tests/test_xlmr_text.py` denetler); birini değiştirirsen diğerini de güncelle.
- Gerçek modelle duman testi varsayılan çalıştırmada hariç: `python -m pytest -m local_model` (paket ya da model yoksa atlanır).

## API kontratı (frontend/Emin ile sözleşme — değiştirirsen haber ver)
Kaynak: `frontend/src/types.ts` (yanıt şekilleri ve query parametre adları birebir). Ayrıntı: `PLAN.md` bölüm 4.
- `POST /auth/register` (çakışma → 409), `POST /auth/login` (OAuth2 form → bearer token), `GET /users/me`
- `GET /movies` → `Paginated[Movie]`: `search`, `genre_id`, `director_id`, `year_min/max`, `runtime_min/max`, `certification`, `language`, `sort` (`avg_rating`|`review_count`|`release_date`|`title`|`weighted_rating`; varsayılan `avg_rating`), `order` (`asc`|`desc`), `page`, `page_size` (1–100)
- `GET /movies/{id}` → `Movie` (yoksa 404 "Film bulunamadı")
- `GET /genres` → `Genre[]`; `GET /directors?search=&limit=` → `Director[]` (limit 1–50)
- `POST /movies/{id}/reviews` (rating zorunlu 1–5, `review_text` opsiyonel; ikinci yorum → 409), `GET /movies/{id}/reviews` (+ `username`)
- `GET` / `PATCH` / `DELETE /movies/{id}/reviews/me` (korumalı; kullanıcının kendi yorumu; yoksa 404, DELETE → 204)
- `GET /users/me/reviews` (korumalı) → `Paginated[Review]`: kullanıcının tüm yorumları
- `GET /movies/{id}/sentiment-summary` → `{positive, neutral, negative, pending}` (grafik için)
- **Hata formatı:** `detail` her zaman string (`types.ts` `ApiError`). 422'de `{"detail": "<alan>: <Türkçe mesaj>", "errors": [...]}` (`app/core/errors.py`).
- **CORS:** frontend origin'ine (`http://localhost:5173`) izin ver.

## Takvim
- 9. hafta ara rapor: auth + inceleme/puan + ortalama trigger'ı doğrulaması + Gemini sentiment + testler/CI hazır olmalı.
- Kendi LLM eğitimi = ileri faz (rapor sonrası).
