# Backend + API + Duygu Analizi — Mehmet'in Geliştirme Planı

> Movie Reviews System • CEN317 • Kıdemli odak: Backend, REST API, JWT, inceleme/puan mantığı, film filtreleme, Gemini duygu analizi, backend testleri + CI.
> **Tek doğru kaynak:** `db/database/schema.sql` (+ `db/README.md`). Backend şemaya uyar, şemayı değiştirmez.
> 9. hafta ara rapor için **Gemini ücretsiz API**; kendi LLM eğitimi ileri faz (Faz 7).

---

## 0. Kapsam ve ekip sınırları

| Kim | Sorumluluk | Seninle kesişim |
| --- | --- | --- |
| **Mehmet (sen)** | FastAPI backend, API uçları, JWT auth, inceleme+puan, film listeleme/filtreleme, Gemini sentiment, testler + CI | — |
| Zeliha | PostgreSQL + **DB şeması (`db/database/schema.sql`)** + trigger'lar + `movie_details` view + TMDB veri çekme (ingest) | Şema onun; ORM modellerini ona birebir uydurursun. Film verisini DB'den sunarsın. |
| Emin | GitHub repo + koordinasyon + **frontend (arayüz)** | Frontend senin API'ni tüketir → **API kontratı (bölüm 4) sizin sözleşmeniz.** CORS'u sen açarsın. |

**Koordinasyon noktaları (baştan netleştir):**
1. **DB şeması** Zeliha'da (`db/database/schema.sql`) → sen SQLAlchemy modellerini onun şemasına **birebir** uydurursun. **Alembic KULLANMIYORUZ**; backend tablo oluşturmaz (`create_all` yok). Şema değişikliği gerekirse Zeliha'ya iletilir.
2. **TMDB ingest** Zeliha'da → sen `GET /movies` ile `movie_details` view'ından sunarsın. Eğer ingest sana kayarsa Faz 3'teki opsiyonel TMDB client adımını aktif et.
3. **Sentiment** `review_text`'e uygulanır, **puandan bağımsızdır**; 3'lü başlıyoruz (`positive` / `neutral` / `negative`).
4. **Ortalama puan ve yorum sayısı** (`movies.avg_rating`, `movies.review_count`) DB trigger'ının işi; backend bu kolonlara yazmaz.

---

**Repo yapısı (klonlandı ✓):** `...\Engineering Design\Movie-Reviews-System\` altında. Bileşen bazlı kurulmuş — kişisel klasör yok, bu da "ortak `backend/`" kararımıza birebir uygun:

```
Movie-Reviews-System/
├── backend/     ← SEN (tüm kodun burada)
├── db/          ← Zeliha
├── frontend/    ← Emin
└── .gitignore · .gitattributes · README.md
```

`.gitignore` hazır ve `.env` · `venv/` · `__pycache__` · `pgdata/` · `*.sqlite`'ı zaten yok sayıyor. Üst klasördeki boş `proje` klasörü gereksiz; silebilirsin.

## 1. Teknoloji (senin tarafın)

FastAPI · SQLAlchemy 2.x · **psycopg 3** (`psycopg[binary]`) · Pydantic · **PyJWT** · **pwdlib[bcrypt]** · python-multipart · httpx · **google-genai** (Gemini, resmi SDK) · pytest · ruff.
Bağlantı: `postgresql+psycopg://...`, DB adı `movie_reviews`.
Migration: **yok.** Şemanın sahibi `db/database/schema.sql` (Zeliha); backend yalnızca o şemaya uyan modeller yazar.

---

## 2. Çalışma kuralı

- Her adım: **Hedef → Yapılacaklar → Kabul kriteri**. Kabul sağlanmadan sonrakine geçme.
- Her adımda anlamlı commit (`feat: 4.1 review endpoint`). Kendi `feature/...` branch'inde çalış, `main`'e PR ile gir.
- `.env` asla commit'lenmez (`.gitignore`).
- Kod yazarken skill kullan: **test-driven-development**, hata çıkınca **systematic-debugging**, iş bitince **verification-before-completion**.

---

## 3. Veri sözleşmesi (`db/database/schema.sql` — tek doğru kaynak)

```
movies(id, tmdb_id, title, original_title, original_language,
       release_date,       # DATE
       overview, runtime,  # runtime: dakika (SMALLINT)
       poster_path, backdrop_path,   # TMDB göreli yolu, örn. /abc.jpg (NULL olabilir)
       certification,      # 'G' | 'PG' | 'PG-13' | 'R' | 'NC-17' | NULL
       avg_rating,         # NUMERIC(3,2), TRIGGER yönetir; yorum yoksa NULL
       review_count,       # TRIGGER yönetir; yorum yoksa 0
       created_at)
genres(id, tmdb_genre_id, name)                    # 18 tür, İngilizce ad
directors(id, tmdb_person_id, name)
movie_genres(movie_id, genre_id)                   # PK (movie_id, genre_id)
movie_directors(movie_id, director_id)             # PK (movie_id, director_id)
users(id, username UNIQUE, email UNIQUE, password_hash, created_at)
reviews(id, movie_id, user_id,
        rating,            # 1–5, ZORUNLU
        review_text,       # NULL ya da dolu metin (boş/boşluk string DB'de reddedilir)
        sentiment_label,   # 'positive' | 'negative' | 'neutral' | NULL
        sentiment_score,   # NUMERIC(3,2), 0–1; etiketle BİRLİKTE dolu/boş
        sentiment_status,  # 'pending' | 'done' | 'failed' | 'skipped'
        created_at, updated_at,
        UNIQUE (user_id, movie_id))

VIEW movie_details     # film listesi/detayı buradan okunur; her film TEK satır
  (id, tmdb_id, title, original_title, original_language, release_date, overview,
   runtime, poster_path, backdrop_path, certification, avg_rating, review_count,
   genre_ids[], genre_names[], director_ids[], director_names[])   # boşsa {} (NULL değil)
```

**Kurallar:**
- `rating` zorunlu (1–5), `review_text` opsiyonel: **`NULL` ya da dolu metin**. API'de boş/boşluk metin `None`'a çevrilir.
- **Tek yorum:** `UNIQUE(user_id, movie_id)` → aynı kullanıcı aynı filme ikinci yorumda **409 Conflict**.
- Duygu analizi **yalnızca `review_text`**'e uygulanır; `rating`'den bağımsız saklanır ve gösterilir.
- **`sentiment_status` akışı:**
  - INSERT: metin yoksa **trigger** `skipped` yapar; metin varsa `pending` (DB default).
  - Metin değişirse **trigger** etiket/skoru siler, durumu `pending`'e çeker (metin silindiyse `skipped`).
  - Backend yalnızca Gemini sonucuna göre `done` (etiket + skor ile **aynı UPDATE'te**) veya `failed` yazar. Sentiment yazmak `updated_at`'i değiştirmez.
- **`movies.avg_rating` ve `movies.review_count` DB trigger'ı ile güncellenir. Backend bu kolonlara ASLA yazmaz** (ORM modelinde salt-okunur tutulur).
- Film listesi ve detayı **`movie_details` view'ından** okunur. Tür/yönetmen filtresi `EXISTS` kalıbıyla `movie_genres` / `movie_directors` üzerinden yapılır (`db/README.md` → Örnek sorgular).
- Seed verisi: 13.757 TMDB yorumu ve 1.373 sahte kullanıcı DB'de hazır. Sahte kullanıcıların `password_hash`'i `!imported-no-login` → giriş yapamazlar. Yeni yorumlar kendi kullanıcılarımızdan.
- **5'liye geçiş notu:** Etiket kümesini tek bir Enum'da (`SentimentLabel`) tut; ileride 5'liye geçmek için sadece o Enum'u ve prompt'u değiştirmek yeterli olsun. (DB tarafındaki CHECK de Zeliha tarafından güncellenmeli.)

---

## 4. API kontratı (senin uçların)

| Metot | Yol | Açıklama |
| --- | --- | --- |
| POST | `/auth/register` | Kayıt (username/email çakışması → 409) |
| POST | `/auth/login` | Giriş → JWT |
| GET | `/users/me` | Token'la kullanıcı |
| GET | `/movies` | `Paginated[Movie]` (`movie_details`). Query: `search`, `genre_id`, `director_id`, `year_min`, `year_max`, `runtime_min`, `runtime_max`, `certification`, `language`, `sort` (`avg_rating` \| `review_count` \| `release_date` \| `title` \| `weighted_rating`, varsayılan `avg_rating`), `order` (`asc` \| `desc`, varsayılan `desc`), `page` (≥1), `page_size` (1–100, varsayılan 20) |
| GET | `/movies/{id}` | `Movie` (`movie_details`); yoksa 404 `"Film bulunamadı"` |
| GET | `/genres` | `Genre[]`, ada göre sıralı |
| GET | `/directors` | `Director[]`; `search`, `limit` (1–50, varsayılan 20) — filtre kutusundaki arama için |
| POST | `/movies/{id}/reviews` | Korumalı. `rating` zorunlu, `review_text` opsiyonel. Film yok → 404, ikinci yorum → **409** |
| GET | `/movies/{id}/reviews` | Film yorumları (+ `username`, `sentiment_label`, `sentiment_score`, `sentiment_status`) |
| GET | `/movies/{id}/sentiment-summary` | `{positive, neutral, negative, pending}`: analizi biten yorumların etiket dağılımı + bekleyenler; film yoksa 404 |
| GET | `/movies/{id}/reviews/me` | Korumalı. Kullanıcının bu filme yorumu; yoksa 404 |
| PATCH | `/movies/{id}/reviews/me` | Korumalı. `rating` ve/veya `review_text` günceller (frontend `ReviewUpdate`) |
| DELETE | `/movies/{id}/reviews/me` | Korumalı. Kullanıcının yorumunu siler → 204 |
| GET | `/users/me/reviews` | Korumalı. `Paginated[Review]`: kullanıcının tüm yorumları (profil sayfası); `page`, `page_size` |

**Kontratın kaynağı:** Emin'in `frontend/src/types.ts` dosyası (`Movie`, `Genre`, `Director`, `MovieFilters`, `MovieSort`, `Paginated<T>`, `Review`, `ApiError`). Yanıt şekilleri ve query parametre adları bununla birebir aynıdır.

**Hata formatı (`ApiError`):** Tüm hatalarda `detail` bir **string**'dir. 422 doğrulama hatalarında `{"detail": "<alan>: <Türkçe kısa mesaj>", "errors": [...]}` döner (`errors` = FastAPI'nin ayrıntılı listesi, hata ayıklama için).

---

## FAZ 0 — Repo, iskelet, bağlantı

### 0.0 — Repo (klonlandı ✓) + branch
- **Durum:** Repo `Movie-Reviews-System/` olarak klonlandı; `main` branch'i mevcut, `backend/` klasörü hazır (boş).
- **Yapılacaklar:** `git checkout -b feature/backend-setup` ile kendi branch'ini aç.
- **Kabul:** `git branch` çıktısında `feature/backend-setup` aktif.

### 0.1 — Backend iskeleti
- **Hedef:** Çalışan boş API.
- **Yapılacaklar:** Repodaki `backend/` klasöründe venv; `fastapi`, `uvicorn`; `backend/app/main.py` → `GET /health`; `backend/requirements.txt`.
- **Kabul:** `uvicorn app.main:app --reload` çalışıyor, `/health` 200, `/docs` açılıyor.

### 0.2 — Config + DB bağlantısı
- **Hedef:** `movie_reviews` PostgreSQL veritabanına bağlan.
- **Yapılacaklar:** Lokal DB'yi `db/README.md` → Kurulum adımlarıyla kur (`schema.sql` + `seed_data.sql`). `app/core/config.py` (Pydantic Settings, `.env`); `app/db/session.py` (SQLAlchemy engine + session, sürücü **psycopg 3**); `DATABASE_URL=postgresql+psycopg://.../movie_reviews`. **`create_all` çağrılmaz.** **CORS:** `CORSMiddleware` ile Emin'in frontend origin'ine (örn. `http://localhost:5173`) izin ver.
- **Kabul:** Backend başlarken DB bağlantı hatası yok (`SELECT 1` başarılı); frontend origin'inden istek CORS'a takılmıyor.

> Commit: `chore: backend scaffold + db connection`.

---

## FAZ 1 — Modeller + Şemalar

### 1.1 — SQLAlchemy modelleri (şemaya göre)
- **Hedef:** `db/database/schema.sql` ile birebir uyumlu ORM. Tablo oluşturma yok.
- **Yapılacaklar:**
  - `app/models/` altında `Movie`, `Genre`, `Director`, `User`, `Review` + bağlantı tabloları `movie_genres`, `movie_directors`; `movie_details` view'ı için salt-okunur `MovieDetails` eşlemesi (`genre_ids/genre_names/director_ids/director_names` → `ARRAY`).
  - Kolon adları/tipleri şemayla aynı (`review_text`, `release_date`, `poster_path`, `backdrop_path`, `runtime`, `certification`, `original_title`, `original_language`...).
  - `movies.avg_rating` / `review_count` modelde **salt-okunur** (backend yazmaz); `server_default`/trigger'lı alanlar (`sentiment_status`, `created_at`, `updated_at`) DB'ye bırakılır, INSERT/UPDATE sonrası değerleri DB'den okunur.
  - `app/core/enums.py`: `SentimentLabel` (`positive`/`negative`/`neutral`) ve `SentimentStatus` (`pending`/`done`/`failed`/`skipped`) — etiket kümesinin **tek** tanımı. DB kolonları `VARCHAR` + CHECK olduğundan native PG ENUM tipi oluşturulmaz.
- **Kabul:** Seed'li DB'den film/yorum okunuyor; şema-model uyum testi (inspector ile tablo/kolon karşılaştırması) yeşil.

### 1.2 — Pydantic şemaları
- **Hedef:** İstek/yanıt tipleri.
- **Yapılacaklar:** `ReviewCreate {rating, review_text?}` (boş/boşluk metin → `None`), `ReviewRead {..., review_text, sentiment_label, sentiment_score, sentiment_status}` (`username` Faz 4.2'de eklenir), tek `MovieRead` (liste ve detay; `types.ts` `Movie` ile birebir 17 alan, `movie_details` view'ından), `GenreRead {id, tmdb_genre_id, name}`, `DirectorRead {id, tmdb_person_id, name}`, `UserCreate/Read`. `rating` için 1–5 doğrulaması.
- **Kabul:** 6'nın üstünde/0 rating 422 veriyor; `review_text: "   "` → `None` olarak işleniyor.

---

## FAZ 2 — Kimlik Doğrulama (JWT)

### 2.1 — Register / Login
- **Yapılacaklar:** bcrypt (pwdlib) ile hash, JWT (PyJWT, HS256, `sub` = kullanıcı id); `POST /auth/register`, `POST /auth/login` → JWT; `app/core/security.py`. Username/email çakışması (`UNIQUE`) → 409. Seed kullanıcıların hash'i (`!imported-no-login`) geçerli bir bcrypt değil → doğrulama istisna fırlatmamalı, 401 dönmeli.
- **Kabul:** Kayıt + giriş geçerli token veriyor; aynı email ile ikinci kayıt 409; seed kullanıcıyla giriş denemesi 401 (500 değil).

### 2.2 — Korumalı erişim
- **Yapılacaklar:** `get_current_user` bağımlılığı; `GET /users/me`.
- **Kabul:** Token'sız 401, token'lı kullanıcıyı döndürüyor.

> Commit: `feat: jwt auth`.

---

## FAZ 3 — Film Servis Uçları

### 3.1 — Film, tür ve yönetmen okuma uçları (filtreler dahil) ✓
- **Yapılacaklar:**
  - `GET /movies` → `Paginated[Movie]`, `GET /movies/{id}` → `Movie` (yoksa 404 `"Film bulunamadı"`). İkisi de **`movie_details` view'ından** okur (türler/yönetmenler dizi olarak gelir, ek JOIN gerekmez).
  - Filtreler (`types.ts` `MovieFilters`): `search` (başlıkta `ILIKE`, `pg_trgm` indeksli; `%`, `_`, `\` kaçışlanır), **tek** `genre_id`, `director_id`, `year_min`/`year_max` (`release_date` yılı), `runtime_min`/`runtime_max`, **tek** `certification`, `language` (`original_language`).
  - Sıralama: `sort` = `avg_rating` \| `review_count` \| `release_date` \| `title` (varsayılan `avg_rating`), `order` = `asc` \| `desc` (varsayılan `desc`); `NULL` değerler her iki yönde sonda; eşitlikte `id`.
  - Sayfalama: `page` ≥ 1, `page_size` 1–100 (varsayılan 20). Önce yalnızca sayfadaki id'ler seçilir, view dizileri sadece o filmler için hesaplanır (derin sayfa 724 ms → 23 ms). İstek başına 2 sorgu: count + sayfa.
  - Tür/yönetmen filtresi **`EXISTS`** ile `movie_genres` / `movie_directors` üzerinden (aynı film tekrar etmez, indeks kullanılır) — bkz. `db/README.md` örnek sorgular.
  - `GET /genres` → `Genre[]` (ada göre sıralı), `GET /directors?search=&limit=` → `Director[]` (limit 1–50).
- **Kabul:** Her filtre tek başına ve birlikte çalışıyor; çok türlü film listede bir kez çıkıyor; sıralamada `NULL`'lar sonda; `total` filtreye göre doğru; geçersiz `sort`/`order`/`certification`/`page_size` → 422.

### 3.2 — (Opsiyonel) TMDB client — *ATLANDI: ingest Zeliha'da*
- **Yapılacaklar:** `app/services/tmdb_client.py` + seed script (film/tür/yönetmen çek, DB'ye yaz).
- **Kabul:** DB'de ≥50 film. *Zeliha yapıyorsa bu adımı atla.*

> Commit: `feat: Faz 3.1 film, tür ve yönetmen okuma uçları`.

### 3.3 — Bayesian ağırlıklı sıralama ✓ (`sort=weighted_rating`, ara rapor 5.4)
- **Neden:** `sort=avg_rating` ham ortalamaya göre sıralar; tek yorumu 5 puan olan filmler başa çıkar (örn. *Stagecoach* 5.0, 2 yorum).
- **Formül:** `W = (v / (v + m)) · R + (m / (v + m)) · C`; v = `review_count`, R = `avg_rating`, C = tüm `reviews.rating` ortalaması, m = `WEIGHTED_RATING_MIN_REVIEWS` (varsayılan 5).
- C, sayfa sorgusunun içinde tek skaler alt sorgu; istek başına hâlâ 2 sorgu (count + sayfa). Yanıt şemasına alan eklenmedi, yalnızca sıralama. Hesap API'de; DB'de kolon/view değişikliği yok.
- Yorumsuz filmler (v = 0) her iki yönde sonda; eşitlikte `id`. Varsayılan sıralama (`avg_rating`) değişmedi.
- **Gerçek DB (13.760 yorum, 14.708 film, C = 3.61, m = 5):** ilk 10 *Parasite* (4.60, 15 yorum), *The Matrix*, *Django Unchained*, *LOTR: Fellowship*… `avg_rating` ilk 10'u ise 1–3 yorumlu 5.0 filmler. `page_size=10` medyan süre: `weighted_rating` 26 ms, `avg_rating` 15 ms.
- **Kabul:** 1 yorumlu 5.0 film, 20 yorumlu 4.6 filmin altında; v = 0 sonda; `order=asc/desc`; m ayardan okunur; geçersiz `sort` → 422; sorgu sayısı 2.

---

## FAZ 4 — İnceleme + Puan (+ ortalama trigger'ı doğrulaması) ✓

### 4.1 — İnceleme oluşturma ✓
- **Yapılacaklar:** `POST /movies/{id}/reviews` (korumalı). `rating` zorunlu (1–5), `review_text` opsiyonel (`NULL` ya da dolu metin). INSERT'te yalnızca `movie_id, user_id, rating, review_text` yazılır; `sentiment_status` DB'ye bırakılır (trigger metinsizse `skipped` yapar). Film yok → 404. `UNIQUE(user_id, movie_id)` ihlali (`IntegrityError`) yakalanır → **409 Conflict**.
- **Kabul:** Giriş yapan kullanıcı puan (ve varsa yorum) ekleyebiliyor; metinsiz yorum `skipped`, metinli `pending` dönüyor; aynı filme ikinci yorum 409.

### 4.2 — İnceleme listeleme ✓
- **Yapılacaklar:** `GET /movies/{id}/reviews` (kullanıcı adı + sentiment alanları + `sentiment_status`, `created_at DESC`, sayfalama).
  - **Not:** `ReviewRead`'e `username` alanı bu adımda eklenir (frontend `Review.username`); `users` ile JOIN'le tek sorguda gelir, N+1 yok.
- **Kabul:** Yorumlar `username` ile listeleniyor.

### 4.3 — Ortalama trigger'ının doğru çalıştığını test et ✓
- **Yapılacaklar:** Backend `movies.avg_rating` / `review_count`'a **yazmaz**; trigger'ın davranışını entegrasyon testiyle doğrula: yorum ekle → `review_count` +1 ve `avg_rating` doğru (2 ondalık); puan güncelle → ortalama değişir; yorum sil → değerler geri hesaplanır; son yorum silinince `avg_rating = NULL`, `review_count = 0`. Yorum ekleme yanıtından sonra `GET /movies/{id}` güncel değeri döndürmeli.
- **Kabul:** Trigger testleri yeşil; kod tabanında bu iki kolona yazan satır yok.

### 4.4 — Kullanıcının kendi yorumu: oku / güncelle / sil ✓
- **Yapılacaklar:** (hepsi korumalı, `CurrentUser`; yorum `(user_id, movie_id)` ile bulunur)
  - `GET /movies/{id}/reviews/me` → kullanıcının bu filme yorumu (`ReviewRead`); yoksa 404.
  - `PATCH /movies/{id}/reviews/me` → `rating` ve/veya `review_text` (frontend `ReviewUpdate = Partial<ReviewCreate>`; boş/boşluk metin → `None`, en az bir alan gelmeli). Yorum yoksa 404.
  - `DELETE /movies/{id}/reviews/me` → 204; yorum yoksa 404.
  - `avg_rating` / `review_count` güncellemesini ve metin değişince `sentiment_status = 'pending'` (metin silinince `skipped`) geçişini **trigger zaten yönetir**; backend bu alanlara yazmaz. Backend yalnızca **metin değiştiyse** sentiment analizini yeniden tetikler (Faz 5.2 akışı).
- **Kabul:** PATCH sonrası ortalama güncel; metin değişince durum `pending` → analiz sonrası `done`/`failed`, sadece puan değişince sentiment korunuyor; DELETE sonrası `review_count` azalıyor; başkasının yorumuna erişim yok.

### 4.5 — Kullanıcının tüm yorumları (profil sayfası) ✓
- **Yapılacaklar:** `GET /users/me/reviews` (korumalı) → `Paginated[Review]`, `username` dahil, `created_at DESC`; `page`, `page_size` (1–100).
- **Kabul:** Yalnızca giriş yapan kullanıcının yorumları dönüyor; sayfalama doğru.

> Commit: `feat: Faz 4 yorum uçları (oluştur, listele, kendi yorumunu oku/güncelle/sil)`.

---

## FAZ 5 — Gemini Duygu Analizi ⭐ (ara rapor için kritik) — 5.1–5.6 ✓

### 5.1 — Gemini client ✓
- **Model seçimi:** `GEMINI_MODEL=gemini-3.5-flash-lite` (Settings varsayılanı da bu). Ücretsiz katmanda aynı Türkçe yorumla ölçüldü:

  | Model | Süre | Sonuç |
  | --- | --- | --- |
  | `gemini-3.8-flash` | 503 (yoğun talep) / 504 / 10 s timeout; thinking=low ile 23–47 s | kullanılamaz |
  | `gemini-3.6-flash` (thinking=minimal) | 1–1,6 s | doğru |
  | `gemini-3.5-flash-lite` | 0,7–1,2 s | 3/3 doğru (olumlu/olumsuz/nötr) |

  Thinking seviyesi ayarlanmıyor (`GEMINI_THINKING_LEVEL` yok); model değişirse yalnızca `.env` güncellenir.
- **Yapılacaklar:** resmi `google-genai` SDK, `GOOGLE_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`; `app/services/sentiment/` (`SentimentProvider` Protocol, `GeminiProvider`, structured output) içinde `analyze(text) -> {label: SentimentLabel, score}`. Aşağıdaki prompt'u kullan, yanıtı JSON parse et; etiket `SentimentLabel`'a çevrilemiyorsa veya skor 0–1 dışındaysa hata say. Skor 2 ondalığa yuvarlanır (NUMERIC(3,2)). Prompt'taki etiket listesi `SentimentLabel`'dan üretilir (elle yazılmaz). Uzun yorumlar gönderilmeden önce kısaltılabilir; DB'deki metin değiştirilmez.
- **Kabul:** Örnek yorum için `{"label": "positive", "score": 0.92}` gibi bir sonuç dönüyor.

**Prompt (3'lü):**
```
Sen bir film yorumu duygu analizi sınıflandırıcısısın.
Verilen yorumu değerlendir ve SADECE şu JSON'u döndür:
{"label": "positive" | "neutral" | "negative", "score": 0.0-1.0}
score = etiketin güven düzeyi.
Yorum: """<REVIEW_TEXT>"""
```

### 5.2 — İnceleme akışına bağla ✓ (BackgroundTasks; yazmadan önce `review_text` aynı mı kontrol edilir)
- **Yapılacaklar:** `POST reviews` ve metni değiştiren `PATCH reviews/me` sonrası `sentiment_status = 'pending'` ise (yani `review_text` doluysa) `analyze()` çağır:
  - Başarılı → `sentiment_label`, `sentiment_score`, `sentiment_status = 'done'` **tek UPDATE'te** yazılır (DB CHECK'leri bunu zorunlu kılar).
  - Gemini hata/timeout/parse hatası → `sentiment_status = 'failed'`; **inceleme yine kaydedilmiş kalır**, sonradan yeniden denenebilir.
  - `review_text` yoksa Gemini çağrılmaz; durum trigger tarafından zaten `skipped`.
  - Backend `pending` / `skipped` değerlerini elle yazmaz (trigger'ın işi).
- **Kabul:** Yorumlu inceleme `done` + etiket/skorla, Gemini hatasında `failed` ile, yorumsuz inceleme `skipped` ile kaydediliyor; puandan bağımsız.

### 5.3 — Sunum ✓ (`GET /movies/{id}/sentiment-summary`)
- **Yapılacaklar:** `GET reviews` yanıtında `sentiment_label`, `sentiment_score`, `sentiment_status` dönsün (frontend `pending`/`failed`/`skipped` için uygun durum gösterir). (İsteğe bağlı: film düzeyinde positive/neutral/negative dağılımı için ayrı uç.)
- **Kabul:** Frontend sentiment'i okuyabiliyor.

### 5.4 — Bekleyen yorumlar için toplu işleyici ✓ (`python -m app.scripts.analyze_pending`)
- **Amaç:** Seed'deki 13.757 `pending` yorumu Gemini ücretsiz kotasını aşmadan, birden çok çalıştırmaya yayarak işlemek. Ara rapor 5.2: *several reviews in one request, limit the number of reviews per run, prioritise popular films, stop without marking any review as failed when the quota is exceeded (HTTP 429), next run continues where the previous one stopped.*
- **Toplu istek:** `SentimentProvider.analyze_batch(items: list[tuple[int, str]]) -> dict[int, SentimentResult]`. `GeminiProvider` N yorumu tek istekte JSON listesi olarak gönderir; `response_schema = list[SentimentBatchItem]` (`[{id, label, score}]`). Yanıtta olmayan, istenmemiş, birden çok kez dönen ya da geçersiz öğeler yazılmaz → o yorumlar `pending` kalır; diğerleri yazılır. `UnavailableProvider` her zaman `SentimentError` fırlatır (CLI anahtarsız çalışmayı reddeder, exit 1).
- **Seçenekler:** `--limit` (200), `--batch-size` (10; ilk sürümde 20'ydi), `--movie-id`, `--retry-failed` (`failed`'ları da al), `--dry-run` (Gemini çağrılmaz, DB'ye yazılmaz; seçimi film bazında gösterir), `--sleep` (batch'ler arası; Gemini'de 4 sn, yerel modelde 0 — bkz. 5.5).
- **Seçim:** `sentiment_status = 'pending'` (kısmi indeks `idx_reviews_pending_sentiment`), sıra `movies.review_count DESC, reviews.id` (popüler filmler önce). En fazla `--limit` yorum çalıştırma başında tek sorguyla seçilir, sonra batch'lere bölünür (yanıtsız kalan yorum aynı çalıştırmada tekrar seçilmez).
- **Yazma:** 5.2'deki yarış koruması (`WHERE id = :id AND review_text = :text`); analiz sürerken metni değişen/silinen yorum ne `done` ne `failed` yazılır.
- **Hatalar** (hiyerarşi: `SentimentError` ← `SentimentRateLimitError`, `SentimentTransientError`):
  - **429** → yeniden denenmez; hiçbir yorum `failed` yapılmadan durur, özet yazılır, **exit 2**; önceki batch'lerin sonuçları kalır.
  - **Geçici** (`SentimentTransientError`: HTTP 408/500/502/503/504, `httpx` timeout/bağlantı/protokol hataları) → üstel beklemeyle en fazla **3 yeniden deneme** (5, 15, 45 sn, ±%20 jitter). Hâlâ başarısızsa o batch'in yorumları **`pending` kalır** (failed değil). **Üst üste 3 batch** böyle biterse servis kötü durumda sayılır: durur, özet yazar, **exit 3**. Başarılı/kalıcı hatalı bir batch sayacı sıfırlar.
  - **Kalıcı** (`SentimentError`: bozuk JSON, şemaya uymayan yanıt, diğer 4xx) → yeniden denenmez, yalnızca o batch `failed`, sonraki batch'e geçilir.
  - **Ctrl+C** → traceback yok; o anki batch yazılmaz (`pending` kalır), özet yazılır, **exit 130**.
  - İlerleme ayrıca tutulmaz; kaldığı yeri `sentiment_status` gösterir, sonraki çalıştırma oradan devam eder.
- **Hata düzeltmesi (`--limit 1000` gerçek çalıştırması):** 503 ve `ReadTimeout` ilk sürümde kalıcı sayıldığı için 15 batch'in 10'u (200 yorum) `failed` oldu. Bu yorumlar `--retry-failed` ile yeniden işlenebilir.
- **Timeout:** tek yorum analizi (`POST`/`PATCH` arka plan görevi) `GEMINI_TIMEOUT_SECONDS` (10 sn), batch istekleri ayrı `GEMINI_BATCH_TIMEOUT_SECONDS` (60 sn; istek bazında `GenerateContentConfig.http_options` ile).
- **SDK yeniden denemesi:** `google-genai` (2.31) `HttpOptions.retry_options` verilmezse yeniden denemez (`retry_args(None)` → `stop_after_attempt(1)`). Yine de istemciye açıkça `HttpRetryOptions(attempts=1)` verilir: tek yeniden deneme katmanı script'tir, SDK varsayılanı ileride değişse bile bekleme katlanmaz. Gerçek SDK ile doğrulandı: timeout'ta tek HTTP çağrısı; batch'te 60 sn, tek yorumda 10 sn timeout.
- **Özet:** işlenen, done, failed, pending kalan (yanıtsız/metni değişti/geçici hata), geçici hata sayısı, yeniden deneme sayısı, kalan toplam pending, süre. Her batch satırı: `N done, M failed, bu batch'te pending kalan: K`.
- **Testler:** `tests/test_sentiment_provider.py` (batch başarı, eksik/fazla/çift/geçersiz id, 429, geçici/kalıcı hata sınıflandırması, batch timeout, SDK retry kapalı), `tests/integration/test_analyze_pending.py` (batch'leme + sleep, eksik id, 429'da durma ve devam, popüler-film-önce, `--limit`/`--movie-id`/`--retry-failed`/`--dry-run`, yarış koruması, 503 → yeniden deneme → başarı, 503×4 → pending, timeout → pending, üst üste 3 geçici → exit 3, bozuk JSON → failed, yeniden deneme sırasında 429, Ctrl+C → özet + 130, exit kodları). Gerçek API yok.
- **Gerçek Gemini ile ölçüm** (`--limit 40 --batch-size 20`, `gemini-3.5-flash-lite`): 2 istek, 9,2 sn, 40/40 `done`. Etiketler: 24 positive, 6 neutral, 10 negative.

  | rating | positive | neutral | negative | toplam |
  | --- | --- | --- | --- | --- |
  | 1–2 | 0 | 0 | 6 | 6 |
  | 3 | 1 | 4 | 3 | 8 |
  | 4–5 | 23 | 2 | 1 | 26 |

- **Not:** TMDB'den gelen seed yorumlarının kalıcılığı Zeliha ile netleşecek.

### 5.5 — Yerel duygu modeli sağlayıcısı ✓ (ara rapor 5.5 / 5e)
- **Amaç:** Gemini'ye ek olarak `ml/`'de eğitilen modellerle (XLM-R ince ayarı, TF-IDF + LR baseline) duygu analizi; geçiş tek ayar: `SENTIMENT_PROVIDER=gemini | local_xlmr | local_tfidf` (varsayılan `gemini`).
- **Kod:** `app/services/sentiment/local.py` → `LocalXlmrProvider`, `LocalTfidfProvider` (ortak taban `LocalProvider`); `SentimentProvider` protokolüne uyar (`analyze` + `analyze_batch`, aynı `SentimentResult`, `SentimentLabel` etiketleri). `score` = seçilen etiketin olasılığı (XLM-R: softmax, TF-IDF: `predict_proba`), 2 ondalık. Fabrika: `provider.py` → `build_sentiment_provider`.
- **Ayarlar:** `LOCAL_XLMR_MODEL_DIR` (`../ml/models/xlmr`), `LOCAL_TFIDF_MODEL_PATH` (`../ml/models/tfidf_lr.joblib`) — göreli yollar `backend/` klasörüne göre çözülür (çalışma dizininden bağımsız); `LOCAL_MODEL_BATCH_SIZE` (16; XLM-R'da CPU'da tek ileri geçişteki yorum sayısı).
- **Lazy import:** torch/transformers/joblib yalnızca model ilk kullanıldığında import edilir; kurulu değilse backend açılır, Gemini modu etkilenmez (test: `app.main` import edilince bu paketler `sys.modules`'ta yok). Bağımlılıklar `requirements-local-model.txt`'te; `requirements.txt` ve CI'a eklenmedi.
- **XLM-R ön işleme:** `app/services/sentiment/xlmr_text.py` — eğitimdeki `ml/xlmr_text.py` ile aynı baş+son kırpma (`max_length` 256 ya da `training_info.json`'daki değer, baştan ~%25). `tests/test_xlmr_text.py` ml testlerindeki örnekleri ve `ml/xlmr_text.py` ile çıktı eşitliğini denetler. Etiketler `label_map.json`'dan (`id2label`) okunur; sınıf sayısı modelle eşleşmeli.
- **Yükleme:** CPU, `torch.inference_mode`; model + tokenizer süreç başına bir kez (kilitli lazy singleton, sağlayıcı örnekleri arasında paylaşılır). Model yoksa/yüklenemezse/paket yoksa `SentimentError` (net mesaj) → mevcut akış yorumu `failed` yapar; başarısız yükleme önbelleğe alınmaz.
- **`analyze_pending`:** yerel modda `--sleep` varsayılanı 0 (rate limit yok); gerçek çalıştırmadan önce model yüklenir, yüklenemezse hiçbir yorum işlenmeden **exit 1** (Gemini'deki anahtarsız davranışla aynı). `--dry-run` modeli yüklemez.
- **Testler:** `tests/test_local_sentiment.py` (sahte torch/transformers/joblib modülleriyle; fabrika seçimi, eksik model/paket → `SentimentError`, etiket eşleme, batch sırası, baş+son kırpma, tek yükleme/thread), `tests/integration/test_analyze_pending.py` (yerel modda sleep, eksik model → exit 1). Gerçek modelle duman testi `tests/test_local_model_real.py` `local_model` işaretli ve varsayılan çalıştırmada hariç (`python -m pytest -m local_model`); CI'ın "atlanan test yok" kontrolünü etkilemez.

### 5.6 — Yedek zincir: Gemini → Groq ✓
- **Amaç:** Gemini kotası dolduğunda (429) ya da geçici hata verdiğinde analiz durmasın; sıradaki sağlayıcı denensin. Ayar: `SENTIMENT_FALLBACK_PROVIDERS` (JSON liste: `groq`, `local_xlmr`, `local_tfidf`; varsayılan `[]` = yedek yok). Ör. `["groq"]` → zincir `gemini → groq`.
- **`GroqProvider`** (`app/services/sentiment/groq.py`): Groq'un OpenAI uyumlu `POST /openai/v1/chat/completions` ucu `httpx` ile çağrılır (yeni SDK yok). Ayarlar: `GROQ_API_KEY` (`SecretStr`), `GROQ_MODEL` (`qwen/qwen3.8-27b`; Groq model listesinde aktif olduğu doğrulandı), `GROQ_TIMEOUT_SECONDS` (30). Qwen3'te düşünme kapalı (`reasoning_effort: "none"`), `temperature` 0.
  - **Prompt ve doğrulama Gemini ile ortak** (`app/services/sentiment/llm.py`: talimatlar, 8000 karakter kırpma, `SentimentResult`/`SentimentBatchItem` doğrulaması, eksik/çift/istenmeyen id'lerin atlanması). Gemini'nin gönderdiği metinler birebir aynı kaldı. Toplu yanıt Groq'ta `{"results": [...]}` nesnesi içinde gelir (JSON nesne modu kökte nesne ister).
  - **`response_format: json_object`.** Strict JSON Schema denendi: `qwen/qwen3.8-27b` ile toplu isteklerin bir kısmı `400 json_validate_failed` döndü (5 denemede 2; şemaya uymayan çıktı). Strict olmayan şema ve `json_object` 5/5 doğruydu; `json_object` seçildi.
  - **Hata eşlemesi Gemini ile aynı:** 429 → `SentimentRateLimitError`; 408/500/502/503/504 ve `httpx` timeout/bağlantı hataları → `SentimentTransientError`; diğerleri (ör. `400 json_validate_failed`, 401) ve bozuk yanıt → `SentimentError` (mesajda Groq hata kodu).
  - **Ücretsiz katman (8K TPM):** toplu istek, tahmini token'a göre (≈3 karakter/token + yorum başına pay, kırpılmış metin üzerinden) en fazla ~3000 token'lık parçalara bölünüp sırayla gönderilir; sıra korunur. Bir parça hata verirse tüm çağrı o hatayla biter (önceki parçalar yazılmaz, yorumlar pending kalır).
- **`FallbackProvider`** (`fallback.py`): birincil `SentimentRateLimitError`/`SentimentTransientError` verirse sıradakini dener; **kalıcı `SentimentError`'da yedeğe geçmez** (aynı girdi yedekte de hatalı olur). Hepsi başarısızsa **son hata, türüyle** fırlatılır → `analyze_pending`'in 429 → exit 2 ve geçici hata → yeniden deneme davranışı korunur. Sonucu yedek verdiyse ve geçişlerde `WARNING`, birincil verdiyse `INFO` log.
- **Fabrika:** yedek listesi boş değilse birincil `FallbackProvider` ile sarılır. Kurulamayan yedek (Groq anahtarı yok; yerel model dosyası ya da paketi yok; birincille aynı ya da tekrar) başlangıçta uyarıyla atlanır; hiçbiri kurulamazsa birincil sarılmadan döner. **Birincil asla değişmez:** Gemini anahtarı yoksa birincil `UnavailableProvider` kalır, yorumlar sessizce Groq'a gitmez; `analyze_pending` bu durumda da exit 1 verir.
- **`analyze_pending`:** başta etkin zinciri yazar (`Duygu sağlayıcısı: gemini → groq`). Yerel modda sleep/yükleme ve anahtarsız çalışmayı reddetme kararları birincile göre verilir.
- **Gerçek Groq ile doğrulama** (`qwen/qwen3.8-27b`, DB'ye yazmadan): tekil İngilizce yorum → `positive 1.0` (~0,4–1 sn); 4 yorumluk batch (İngilizce + Türkçe) 4/4 denemede aynı ve doğru sonuç (~0,8–1,8 sn).
- **Testler:** `tests/test_groq_provider.py` (`httpx.MockTransport`; başarılı yanıt, istek gövdesi, 429/5xx/4xx/timeout/ağ eşlemesi, bozuk JSON ve zarf, `json_validate_failed`, batch parçalama + sıra, sonraki parçada 429), `tests/test_fallback_provider.py` (429/geçici → yedek, kalıcı → yedek yok, sıralı deneme, hepsi başarısız → son hata türü, fabrika zinciri, anahtarsız Groq/eksik yerel model/paket atlanır, birincil değişmez, `SecretStr`), `tests/integration/test_analyze_pending.py` (zincir yazdırılır, 429'da yedek yazar, hepsi 429 → exit 2 ve pending, kalıcı hata → yedek yok, kullanılamayan birincil → exit 1). `conftest.py` testlerde `GROQ_API_KEY` ve yedek zincirini boşaltır (gerçek ağa çıkılmaz).

> **Sentiment provider soyutlaması (önemli):** `analyze()`'ı bir arayüz arkasına koy (örn. `SentimentProvider` → `GeminiProvider`). Böylece Faz 7'de kendi modeline geçiş tek satır konfig olur.
> Commit: `feat: gemini sentiment on reviews`.
> **Bu faz bitince senin MVP'n hazır → 9. hafta ara raporunun "mevcut durum" bölümü bu haliyle yazılır.**

---

## FAZ 6 — Test + CI ✓

### 6.1 — Testler ✓
- **Yapılacaklar:** pytest ile auth, inceleme ekleme (409 dahil), filtreler, ortalama trigger'ı, `sentiment_status` geçişleri, sentiment (Gemini **mock'lu**). Testler gerçek PostgreSQL'e karşı çalışır (trigger/view SQLite'ta yok); test DB'si `db/database/schema.sql` ile kurulur, her test transaction içinde çalışıp geri alınır. Mocking CEN315 Test Engineering ile birebir örtüşür.
- **Yapı:** `tests/` birim testleri (DB'siz `client` fixture'ı; DB'ye dokunursa test düşer), `tests/integration/` gerçek PostgreSQL (`@pytest.mark.integration`, `TEST_DATABASE_URL` yoksa skip). `tests/conftest.py` `GOOGLE_API_KEY`'i zorla boşaltır: hiçbir test gerçek Gemini'ye çıkmaz.
- **Kabul:** `pytest` yeşil (276 test).

**Gemini mock'u (dependency override + FakeProvider, `tests/integration/conftest.py`):**
```python
def test_post_with_text_marks_done(client, movie, user, sentiment):
    sentiment.result = SentimentResult(label=SentimentLabel.NEGATIVE, score=0.81)
    client.post(
        f"/movies/{movie.id}/reviews",
        json={"rating": 5, "review_text": "Berbat bir filmdi"},
        headers=user.headers,
    )
    assert sentiment.calls == ["Berbat bir filmdi"]
```

### 6.2 — CI (GitHub Actions) ✓
- **Dosya:** `.github/workflows/backend-ci.yml` (repo kökü). README'de CI rozeti var.
- **Tetikleyici:** `main`'e push ve `main`'e açılan PR; yalnızca `backend/**`, `db/database/schema.sql` veya workflow dosyası değişince.
- **Ortam:** `ubuntu-latest`, Python 3.10 (lokal ile aynı) + pip cache, `postgres:18` servisi (health check'li). Boş `movie_reviews_test` DB'sine `psql -v ON_ERROR_STOP=1` ile `schema.sql` yüklenir. `TEST_DATABASE_URL` bu DB'yi gösterir; `DATABASE_URL` ve `SECRET_KEY` sahte; **`GOOGLE_API_KEY` yok**.
- **Adımlar:** `pip install -r backend/requirements.txt` → `ruff check backend` → `pytest backend -v --junitxml=...` → JUnit raporunda **`skipped == 0`** kontrolü (entegrasyon testleri sessizce atlanırsa CI kırmızı olur).
- **Doğrulama:** actionlint 1.7.12 ile 0 hata; aynı adımlar lokalde boş bir DB'ye karşı çalıştırıldı (217 passed, skipped=0); `TEST_DATABASE_URL` boşken skip kontrolü exit 1 verdi.
- **Elle yapılacak (repo sahibi):** GitHub → Settings → Branches → `main` için branch protection: "Require status checks to pass" → `Backend CI / test`. Böylece "CI yeşil olmadan merge yok" kuralı zorunlu olur.
- **Kabul:** PR açınca testler otomatik çalışıyor; kırmızı CI'da merge engelli.

> Commit: `ci: backend GitHub Actions workflow`.

---

## FAZ 7 (İLERİ — rapor sonrası) — Kendi LLM Eğitimi

> Amaç: Gemini yerine/yanında kendi **fine-tuned** duygu analizi modelin. 9. hafta için gerekmez.

- **Veri:** Etiketli film yorumu seti (IMDb 50k veya Türkçe yorum verisi); 3 sınıf (`positive`/`neutral`/`negative`, `SentimentLabel` ile aynı küme). DB'deki yorumlar İngilizce.
- **Model:** HuggingFace transformer fine-tune — İngilizce için DistilBERT, **Türkçe yorumlar için BERTurk** (`dbmdz/bert-base-turkish-cased`).
- **Eğitim:** `transformers` + `datasets`; train/val ayrımı, accuracy/F1 raporla.
- **Servisleştirme:** ✓ yapıldı → FAZ 5.5 (`SENTIMENT_PROVIDER=local_xlmr | local_tfidf`).
- **Rapor:** Final raporunda "geliştirilebilir yönler" + yöntem/sonuç olarak yaz.

---

## İleri faz notları (kod yok)

- **Ağırlıklı ortalama (Bayesian) ile sıralama:** ✓ yapıldı → FAZ 3.3 (`sort=weighted_rating`). Frontend'de sıralama seçeneği olarak sunulması Emin'e bırakıldı.

---

## Frontend entegrasyonu (Emin ile)

Emin arayüzü yapacak ve senin API'ni tüketecek. Senin tarafında tutman gerekenler:

- **API kontratı = sözleşme.** Bölüm 4'teki uçlar ve bölüm 1.2/3'teki yanıt şekilleri Emin için sabittir; değiştirmen gerekirse ona önceden haber ver.
- **CORS:** FastAPI'de `CORSMiddleware` ile frontend origin'ine izin (Faz 0.2). Açılmazsa tarayıcı istekleri bloklanır — en sık yaşanan entegrasyon hatası budur.
- **JWT akışı:** `login` token döndürür → Emin token'ı saklar ve `Authorization: Bearer <token>` header'ıyla gönderir. Korumalı uçlar (inceleme ekleme vb.) bunu bekler.
- **OpenAPI `/docs`:** Swagger arayüzü Emin için hazır referanstır; uçları ve şemaları oradan görür, ayrı doküman yazmana gerek kalmaz.
- **Tutarlı hata formatı:** 401/404/409/422 durumlarında `detail` her zaman **string** (`types.ts` `ApiError`); Emin arayüzde doğrudan gösterebilir (409 = "bu filme zaten yorum yaptınız" / "kullanıcı adı ya da email kullanımda"). 422'de ek olarak `errors` listesi gelir (`app/core/errors.py`).
- **Görseller:** `poster_path` / `backdrop_path` göreli yoldur; tam adres `https://image.tmdb.org/t/p/w500<path>`. `NULL` olabilir → yer tutucu görsel.
- **Lokal çalışma:** backend `:8000`, frontend ayrı port (`:5173`); Emin base URL olarak `http://localhost:8000` kullanır. Bu ikisini baştan konuşun.

---

## Kontrol noktaları (ders takvimi)

| Hafta | Senin tarafında olması gereken |
| --- | --- |
| 9. hafta | Faz 0–6 bitmiş (auth + film filtreleri + inceleme/puan + ortalama trigger'ı doğrulaması + Gemini sentiment + testler/CI) → **ara rapor** |
| 10–13 | Filtreleme/iyileştirme desteği, Faz 7 başlangıcı (opsiyonel) |
| 14. hafta | Kararlı backend + testler; Faz 7 opsiyonel → **final + sunum** |

---

## .env.example (backend)

```
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/movie_reviews
SECRET_KEY=degistir-bunu
ACCESS_TOKEN_EXPIRE_MINUTES=60
SENTIMENT_PROVIDER=gemini
GOOGLE_API_KEY=buraya-gemini-key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_TIMEOUT_SECONDS=10
GEMINI_BATCH_TIMEOUT_SECONDS=60
SENTIMENT_FALLBACK_PROVIDERS=["groq"]
GROQ_API_KEY=buraya-groq-key
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_TIMEOUT_SECONDS=30
LOCAL_XLMR_MODEL_DIR=../ml/models/xlmr
LOCAL_TFIDF_MODEL_PATH=../ml/models/tfidf_lr.joblib
LOCAL_MODEL_BATCH_SIZE=16
WEIGHTED_RATING_MIN_REVIEWS=5
# TMDB_API_KEY=... (yalnızca ingest sana kalırsa)
```

## Ek: Git akışı (repo klonlandı ✓)

Repo yerinde: `...\Engineering Design\Movie-Reviews-System\`. Bundan sonraki döngü:

```bash
cd "...\Engineering Design\Movie-Reviews-System"
git checkout -b feature/backend-setup     # kendi branch'in
# backend/ içinde çalış
git add .
git commit -m "feat: ..."
git push -u origin feature/backend-setup
# GitHub'da Pull Request aç → arkadaşların incelesin → main'e merge
```
Not: Doğrudan `main`'e push yok; her iş kendi branch'inde + PR. `.env` zaten `.gitignore`'da — güvenle kullan.
