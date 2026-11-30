# ml/ — Yerel duygu analizi modeli (ara rapor 5.5)

Backend runtime'ından ayrı çalışma alanı: veri hazırlama, manuel etiketleme, ileride model eğitimi
ve değerlendirme. Backend'in bağımlılıklarına dokunmaz; kendi ortamı vardır.

## Kurulum (Windows)

```powershell
cd ml
py -3.10 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

> Bu makinede Windows Uygulama Denetimi venv içindeki `.exe`'leri (`pytest.exe`, `ruff.exe`)
> engelliyor. Komutlar her zaman `python -m ...` ile, `ml/` klasöründen çalıştırılır
> (aşağıda `python` = `venv\Scripts\python.exe`).

DB adresi sırasıyla `--database-url`, `DATABASE_URL` ortam değişkeni ya da `backend/.env`'den
okunur. Scriptler DB'ye **yalnızca okur** (salt okunur transaction; yazma denemesi reddedilir).

## 1. Manuel etiketleme örneklemi

```powershell
python -m sample_for_annotation
```

- Metinli yorumlardan **300** tane: rating'e göre tabakalı (**1–2 / 3 / 4–5**, her biri 100),
  film başına en fazla **3** yorum, `random_state = 42`. Yorumlar id'ye göre sıralanıp sabit
  tohumla karıştırılır, aynı DB içeriğiyle her çalıştırmada aynı örneklem çıkar.
- Var olan `annotation_*.xlsx` dosyalarının üzerine yazmaz (etiket içerebilir); bilerek yeniden
  üretmek için `--force`.

| Dosya | İçerik |
| --- | --- |
| `data/annotation_A.xlsx` | Örneklemin **tamamı (300 yorum)**. 1. sayfa yönerge; 2. sayfa `id`, `review_text`, `label` (açılır liste), `not`. Rating ve Gemini etiketi **yok**. |
| `data/annotation_B.xlsx` | Bu 300'den rating grubuna göre tabakalı **100 yorum** (1–2: 34, 3: 33, 4–5: 33; `random_state = 42`), A'dan **farklı sırada**. Aynı biçim. |
| `data/heldout_movies.json` | Örneklemdeki film id'leri. **Bu filmlerin hiçbir yorumu eğitim/doğrulamada kullanılmaz** (film düzeyinde sızıntıyı önler). |
| `data/sample_300_key.csv` | `id, movie_id, rating, rating_bucket, in_B` — sonradan rating × etiket analizi için. **Etiketleyicilere verilmez.** |

### Etiketleyicilere

- A ve B dosyaları iki farklı kişiye verilir; birbirlerinin dosyasını ve `sample_300_key.csv`'yi
  görmeden, konuşmadan etiketlerler. A 300 yorumun hepsini, B ise 100 yorumu etiketler.
- Yönerge (dosyanın ilk sayfası): yazarın filme karşı **genel tutumu**; **puanı tahmin etmeye
  çalışma**; karışık ama dengeliyse **neutral**.

## 2. Uyum ve gold etiketler

```powershell
python -m agreement
```

- Ekrana: **yalnızca iki dosyada ortak olan 100 yorum** üzerinden uyum yüzdesi, **Cohen's kappa**,
  karışıklık matrisi (satır = A, sütun = B). A'daki diğer 200 yorumun B karşılığı olmaması hata
  değildir.
- Etiketsiz/geçersiz etiketli satır ya da B'de olup A'da olmayan yorum varsa hata verir, hiçbir
  şey yazmaz.
- `data/disagreements.xlsx`: ortak yorumlardaki anlaşmazlıklar; hakem `final_label` sütununu
  doldurur, script tekrar çalıştırılır. Girilmiş `final_label` değerleri yeniden üretimde korunur.
- `data/gold_300.csv`: **A'nın 300 yorumu**; `id, label, source, review_text`. Etiket A'dan gelir;
  ortak 100'deki anlaşmazlıklarda hakem kararı kullanılır. `source` = `single` (yalnız A) |
  `agreed` (A = B) | `adjudicated` (hakem) | `unresolved` (karar yok, `label` boş).

Kappa yorumu (Landis & Koch): 0,41–0,60 orta, 0,61–0,80 önemli, 0,81+ neredeyse tam uyum.

## 3. Veri seti, TF-IDF baseline ve değerlendirme

```powershell
python -m export_dataset    # DB -> data/dataset.csv (salt okunur)
python -m train_baseline    # -> models/tfidf_lr.joblib
python -m evaluate          # -> results.md
```

Üçü de idempotent: Gemini toplu analizi ilerledikçe **aynen** yeniden çalıştırılır, dosyalar
baştan yazılır.

- **export_dataset:** `sentiment_status = 'done'` yorumlar (`id, movie_id, review_text, rating,
  sentiment_label, sentiment_score`); `heldout_movies.json`'daki filmlerin yorumları **hariç**.
  Sınıf dağılımını yazdırır. Ayrıca `data/dataset_meta.json` (aktarım zamanı, DB durumu, sayılar)
  ve `data/heldout_gemini.csv` (gold örneklemindeki yorumların Gemini etiketi; yalnızca
  "Gemini vs gold" karşılaştırması için, eğitimde kullanılmaz).
- **Bölme:** film bazında gruplu ~%90 train / %10 validation (`random_state = 42`). Filmin tarafı
  `sha256(random_state:movie_id)` ile belirlenir: bir filmin bütün yorumları aynı taraftadır ve veri
  seti büyüdüğünde mevcut filmler taraf değiştirmez.
- **train_baseline:** `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)` +
  `LogisticRegression(class_weight="balanced", max_iter=2000)`; yalnızca train kısmıyla, Gemini
  etiketleriyle eğitilir.
- **evaluate:** `--models` ile model türü seçilir (varsayılan: dosyası olan tüm modeller; yeni model
  `MODEL_REGISTRY`'ye eklenir). Her test setinde accuracy, macro-F1, sınıf bazında
  precision/recall/F1, karışıklık matrisi ve yorum başına CPU tahmin süresi (toplu ve tekil):
  - a) validation (Gemini etiketi doğru kabul edilir)
  - b) `data/gold_300.csv` — yoksa "etiketleme bekleniyor"; `unresolved` satırlar hariç
  - c) `data/turkish_eval.csv` (`review_text, label`) — yoksa atlanır
  - Ek: gold varsa **Gemini vs gold** ve **puan etiketi vs gold** (1–2 negative, 3 neutral,
    4–5 positive); gold yoksa validation'da **puan etiketi vs Gemini** (uyum + Cohen's kappa).
  - Sonuç `results.md`'ye yazılır (başta veri tarihi ve satır sayıları). Model eski train kümesiyle
    eğitilmişse uyarı verir.

## Testler

```powershell
python -m pytest
python -m ruff check .
```

Testler DB'ye bağlanmaz.

## Repo kuralları

- `data/*.xlsx` ve `data/*.csv` repoda tutulur (tekrarlanabilirlik); **istisna:** büyük ve
  yeniden üretilebilir `data/dataset.csv`, `data/dataset_meta.json`, `data/heldout_gemini.csv`
  `.gitignore`'da. `results.md` repoda tutulur.
- Model dosyaları (`*.joblib`, `checkpoints/`, `models/`) ve `venv/` `.gitignore`'da.
