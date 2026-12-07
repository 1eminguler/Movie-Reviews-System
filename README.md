<div align="center">

# Movie Reviews

**Film yorumlarını duygu analiziyle okuyan sinema portalı**

CEN317 Mühendislik Tasarım Projesi

[![Backend CI](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/backend-ci.yml/badge.svg?branch=main)](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/backend-ci.yml)
[![Frontend CI](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/frontend-ci.yml/badge.svg?branch=main)](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/frontend-ci.yml)
[![Frontend Pages](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/frontend-pages.yml/badge.svg?branch=main)](https://github.com/1eminguler/Movie-Reviews-System/actions/workflows/frontend-pages.yml)

**[Canlı demo](https://1eminguler.github.io/Movie-Reviews-System/)** · **[API belgeleri](https://movie-reviews-api-qbai.onrender.com/docs)**

<img src="docs/images/anasayfa.jpg" alt="Ana sayfa: haftanın seçkileri döner film şeridi" width="900">

</div>

---

## İçindekiler

- [Proje hakkında](#proje-hakkında)
- [Canlı demo](#canlı-demo)
- [Özellikler](#özellikler)
- [Ekran görüntüleri](#ekran-görüntüleri)
- [Mimari](#mimari)
- [Ekip](#ekip)
- [Yerelde çalıştırma](#yerelde-çalıştırma)
- [Yayın](#yayın)
- [Katkı kuralları](#katkı-kuralları)

## Proje hakkında

Movie Reviews; filmleri listeleyen, filtreleyen ve kullanıcıların puan verip yorum yazabildiği bir sinema portalıdır. Her yorum bir dil modeliyle **olumlu / nötr / olumsuz** olarak sınıflandırılır. Böylece bir filmin yalnızca ortalama puanı değil, izleyicinin genel duygusu da görülür.

Veritabanında TMDB'den alınmış **14.708 film**, **1.373 kullanıcı** ve **13.757 yorum** bulunur.

## Canlı demo

| | Adres |
|---|---|
| Web sitesi | https://1eminguler.github.io/Movie-Reviews-System/ |
| API | https://movie-reviews-api-qbai.onrender.com |
| API belgeleri (Swagger) | https://movie-reviews-api-qbai.onrender.com/docs |

> **Not:** Backend, Render'ın ücretsiz planında çalışır ve bir süre istek gelmezse uykuya geçer. Uzun bir aradan sonraki ilk açılış **40-60 saniye** sürebilir; bu sırada sitenin altında "Waking up the server…" uyarısı görünür. Sonraki istekler hızlıdır.

## Özellikler

- **Film keşfi:** 14 binden fazla film arasında başlığa göre arama; tür, yönetmen, yıl, süre, yaş sınırı ve dile göre filtreleme; puana, yorum sayısına, tarihe ve ada göre sıralama.
- **Haftanın seçkileri:** ana sayfada her pazartesi yenilenen, döner 3B film şeridi.
- **Film detayı:** afiş, arka plan, künye, yönetmen ve türler; puan dağılımı ve tüm yorumlar.
- **Puan ve yorum:** 1-5 yıldız puan, isteğe bağlı yorum metni; kullanıcı kendi yorumunu düzenleyip silebilir. Film ortalaması her yorumda veritabanında yeniden hesaplanır.
- **Duygu analizi:** yeni yorumlar kaydedildikten hemen sonra arka planda Gemini ile sınıflandırılır; kota dolarsa Groq devreye girer. Her yorumun yanında etiket ve güven oranı, film sayfasında izleyici duygusu özeti görünür.
- **Hesap ve profil:** kayıt ve giriş (JWT), görünen ad, hakkında yazısı ve profil fotoğrafı; herkese açık kullanıcı profilleri.
- **Listeler:** her kullanıcıda hazır gelen *Watched* ve *Watchlist* listeleri; özel ya da herkese açık yeni listeler; filmi tek tıkla listeye ekleme.
- **Mobil uyum:** tüm sayfalar telefon ekranına göre düzenlenir.
- **Demo modu:** frontend, backend olmadan tarayıcı içindeki örnek veriyle de çalışabilir (bkz. [frontend/README.md](frontend/README.md)).

## Ekran görüntüleri

<table>
  <tr>
    <td width="50%"><img src="docs/images/filmler.jpg" alt="Film listesi, tür filtresi ve sıralama"></td>
    <td width="50%"><img src="docs/images/film-detay.jpg" alt="Film detay sayfası"></td>
  </tr>
  <tr>
    <td align="center"><b>Film listesi:</b> arama, tür şeridi, sıralama ve ek filtreler</td>
    <td align="center"><b>Film detayı:</b> künye, ortalama puan, yorum yazma ve listeye ekleme</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/yorumlar.jpg" alt="Yorumlar ve izleyici duygusu özeti"></td>
    <td width="50%"><img src="docs/images/profil.jpg" alt="Kullanıcı profili"></td>
  </tr>
  <tr>
    <td align="center"><b>Yorumlar:</b> her yorumda duygu etiketi, yanda duygu ve puan dağılımı</td>
    <td align="center"><b>Profil:</b> kullanıcının yorumları, listeleri ve istatistikleri</td>
  </tr>
</table>

<p align="center">
  <img src="docs/images/mobil.jpg" alt="Film detay sayfasının mobil görünümü" width="260"><br>
  <b>Mobil görünüm</b>
</p>

## Mimari

```mermaid
flowchart LR
    U([Kullanıcı]) --> FE["Frontend<br/>React · GitHub Pages"]
    FE -- "REST / JSON" --> BE["Backend<br/>FastAPI · Render"]
    BE -- SQLAlchemy --> DB[("PostgreSQL<br/>Neon")]
    BE -- "duygu analizi" --> LLM["Gemini<br/>yedek: Groq"]
    FE -. "afiş ve görseller" .-> TMDB["TMDB görsel sunucusu"]
```

| Katman | Teknolojiler | Klasör | Belge |
|---|---|---|---|
| Frontend | React 19, TypeScript, Vite, React Router 7, TanStack Query, Tailwind CSS 4, Motion, MSW, Playwright | [`frontend/`](frontend) | [frontend/README.md](frontend/README.md) |
| Backend | Python 3.10, FastAPI, SQLAlchemy, Pydantic, JWT, Gemini / Groq, pytest, Ruff | [`backend/`](backend) | [backend/README.md](backend/README.md) |
| Veritabanı | PostgreSQL 18 (şema, trigger'lar, view, migration'lar, seed verisi), TMDB içe aktarma betikleri | [`db/`](db) | [db/README.md](db/README.md) |
| Yerel model | TF-IDF + lojistik regresyon, XLM-RoBERTa ince ayarı | [`ml/`](ml) | [ml/README.md](ml/README.md) |

Veritabanının ER diyagramı: [`db/database/er-diagram.png`](db/database/er-diagram.png)

## Ekip

| Kişi | GitHub | Sorumluluk |
|---|---|---|
| Mehmet Emin Güler | [@1eminguler](https://github.com/1eminguler) | Frontend (`frontend/`), GitHub Pages yayını |
| Mehmet Güngör | [@Mehmetgngr](https://github.com/Mehmetgngr) | Backend (`backend/`), duygu analizi ve yerel model (`ml/`), Render yayını |
| Zeliha | [@zeliha-gul](https://github.com/zeliha-gul) | Veritabanı (`db/`): şema, migration'lar, veri; Neon |

## Yerelde çalıştırma

Gereksinimler: **Node.js** (LTS), **Python 3.10**, **PostgreSQL** (test edilen sürüm 18).

Yalnızca arayüze bakmak istiyorsanız 1. ve 2. adımları atlayıp frontend'i [demo modunda](#yalnızca-frontend-demo-modu) çalıştırmanız yeterli.

### 1. Veritabanı

`movie_reviews` adında UTF8 bir veritabanı açın, ardından şemayı ve veriyi `db/` klasöründen yükleyin:

```bash
cd db
psql -U postgres -d movie_reviews -f database/schema.sql
psql -U postgres -d movie_reviews -f database/seed_data.sql
```

pgAdmin ile kurulum, eski veritabanını güncelleyen migration'lar ve kontrol sorguları için: [db/README.md](db/README.md#kurulum)

### 2. Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # macOS / Linux: cp .env.example .env
```

`.env` içinde en az şu değerleri doldurun:

| Değişken | Açıklama |
|---|---|
| `DATABASE_URL` | Örn. `postgresql+psycopg://postgres:parola@localhost:5432/movie_reviews` |
| `SECRET_KEY` | JWT imzası için uzun, rastgele bir değer |
| `GOOGLE_API_KEY` | Duygu analizi için Gemini anahtarı; boş kalırsa yorumlar yine kaydedilir ama analiz edilmez |

Diğer değişkenler (`SENTIMENT_PROVIDER`, `SENTIMENT_FALLBACK_PROVIDERS`, `GROQ_API_KEY`, `CORS_ORIGINS` vb.) [`backend/.env.example`](backend/.env.example) içinde açıklamalarıyla birlikte listelenir.

Sunucuyu başlatın:

```bash
python -m uvicorn app.main:app --reload
```

API `http://localhost:8000` adresinde açılır. `/health` sunucunun, `/health/db` veritabanı bağlantısının durumunu gösterir; uç noktaların tamamı `http://localhost:8000/docs` adresindedir.

Testler ve lint:

```bash
python -m pytest
python -m ruff check .
```

> Entegrasyon testleri yalnızca `TEST_DATABASE_URL` ile verilen ayrı bir veritabanına bağlanır; bu değişken boşsa o testler atlanır.

### 3. Frontend

```bash
cd frontend
npm ci
copy .env.example .env         # macOS / Linux: cp .env.example .env
npm run dev
```

Uygulama `http://localhost:5173` adresinde açılır ve `.env` içindeki `VITE_API_URL` (varsayılan `http://localhost:8000`) adresindeki backend'e bağlanır.

#### Yalnızca frontend (demo modu)

Backend ve veritabanı olmadan, tarayıcı içindeki örnek veriyle çalıştırmak için 3. adımdaki `.env` dosyasında `VITE_USE_MOCK=true` yapıp `npm run dev` çalıştırın. Ayrıntılar: [frontend/README.md](frontend/README.md)

## Yayın

| Parça | Nerede | Nasıl |
|---|---|---|
| Frontend | GitHub Pages | `main` dalına `frontend/` altında bir değişiklik birleşince [`frontend-pages.yml`](.github/workflows/frontend-pages.yml) siteyi gerçek backend adresiyle derleyip yayınlar. Yayını yalnızca depo sahibinin tetiklediği çalışmalar yapar. |
| Backend | Render (`movie-reviews-api`, Frankfurt, ücretsiz plan) | Kök dizindeki [`render.yaml`](render.yaml) Blueprint'i; `main` dalındaki `backend/` klasöründen kurulur ve `/health` ile denetlenir. |
| Veritabanı | Neon (PostgreSQL) | Şema ve veri `db/database/` dosyalarından yüklenir; bağlantı adresi Render'da `DATABASE_URL` olarak tutulur. |

Gizli değerler (`DATABASE_URL`, `GOOGLE_API_KEY`, `GROQ_API_KEY`) depoda tutulmaz; Render panelinde girilir. `SECRET_KEY` Render tarafından üretilir.

## Katkı kuralları

- `main` dalı korumalıdır: doğrudan push yapılmaz, her değişiklik bir dal ve pull request ile gelir.
- Birleştirmeden önce şu kontrollerin geçmesi gerekir:
  - **`test`** (Backend CI): Ruff ve pytest; şema gerçek bir PostgreSQL'e yüklenir ve hiçbir test atlanmamalıdır.
  - **`check`** (Frontend CI): oxlint, TypeScript derlemesi ve hem gerçek hem demo modunda `vite build`.
  - **`e2e`** (Frontend CI): demo modunda derlenen siteye karşı Playwright testleri.
- Herkes kendi klasöründe çalışır (bkz. [Ekip](#ekip)); başka bir alanı etkileyen değişiklikler için o alanın sahibine issue açılır.
