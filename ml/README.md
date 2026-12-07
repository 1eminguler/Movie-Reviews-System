# ml/ — Yerel duygu analizi modeli

Backend runtime'ından ayrı çalışma alanı: veri hazırlama, manuel etiketleme, model eğitimi
(TF-IDF + lojistik regresyon, XLM-RoBERTa) ve değerlendirme. Güncel sonuçlar: [results.md](results.md). Backend'in bağımlılıklarına dokunmaz; kendi ortamı vardır.

## Kurulum (Windows)

```powershell
cd ml
py -3.10 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

> Komutlar `ml/` klasöründen ve modül olarak (`python -m ...`) çalıştırılır; bazı Windows
> makinelerinde uygulama denetimi venv içindeki `.exe`'leri (`pytest.exe`, `ruff.exe`)
> engelleyebiliyor, `python -m` her ortamda çalışır. Aşağıda `python` = `venv\Scripts\python.exe`
> (macOS / Linux: `venv/bin/python`).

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
- **evaluate:** `--model tfidf_lr xlmr` ile model türü seçilir (varsayılan: dosyası olan tüm
  modeller; yeni model `MODEL_REGISTRY`'ye eklenir). Özet tabloda modellerin yanında baseline'lar da
  yer alır: puandan türetilen etiket ve (gold setinde) Gemini. Her test setinde accuracy, macro-F1, sınıf bazında
  precision/recall/F1, karışıklık matrisi ve yorum başına CPU tahmin süresi (toplu ve tekil):
  - a) validation (Gemini etiketi doğru kabul edilir)
  - b) `data/gold_300.csv` — yoksa "etiketleme bekleniyor"; `unresolved` satırlar hariç
  - c) `data/turkish_eval.csv` (`review_text, label`) — yoksa atlanır
  - Ek: gold varsa **Gemini vs gold** ve **puan etiketi vs gold** (1–2 negative, 3 neutral,
    4–5 positive); gold yoksa validation'da **puan etiketi vs Gemini** (uyum + Cohen's kappa).
  - Sonuç `results.md`'ye yazılır (başta veri tarihi ve satır sayıları). Model eski train kümesiyle
    eğitilmişse uyarı verir.

### Türkçe değerlendirme seti (translate-test)

```powershell
python -m translate_gold          # data/turkish_eval.csv zaten 100 satırsa bir şey yapmaz
python -m translate_gold --force  # baştan çevir
```

- `gold_300.csv`'den sınıf oranları korunarak (`random_state=42`, büyük kalan yöntemi) 100 yorum
  seçilir: 39 positive, 38 negative, 23 neutral. Etiket gold'dan **aynen** gelir; çeviriden sonra
  yeniden etiketlenmez.
- Metin tam olarak (kırpılmadan) Türkçeye çevrilir. Çeviriyi `backend/.env`'deki `GOOGLE_API_KEY` +
  `GEMINI_MODEL` ile Gemini yapar; anahtar yoksa ya da 429 gelirse `GROQ_API_KEY` ile Groq'a
  geçilir. Prompt duygu tonunu, ironiyi ve argoyu korumayı, yorum eklememeyi ister.
- İstekler 5'li gruplarla gider. Her gruptan sonra `data/turkish_eval.progress.json`'a yazılır
  (gitignore'da), bu yüzden yarıda kesilen çalıştırma tekrar başlatılınca kaldığı yerden sürer.
- Çıktı sütunları: `id, review_text` (Türkçe), `label`, `source_text_len` (özgün metnin karakter
  sayısı).

**Sınırlama:** Bu set gerçek Türkçe kullanıcı yorumlarından oluşmuyor; İngilizce gold yorumların
makine çevirisi (translate-test). Bu yüzden ölçtüğü şey, modelin *çevrilmiş* Türkçe metinde
etiketi koruyup koruyamadığıdır. Ana dili Türkçe olan yazarların üslubu, argosu, yazım hataları ve
Türkçe film kültürüne özgü ifadeler sette yok. Çeviri ironiyi ve ince tonu kaydırabilir ya da
düzleştirebilir, ama etiket özgün metne göre kaldı; bu da gürültü ekler. Türkçe sonuçlar
gerçek Türkçe yorumlardaki başarının **yaklaşık bir göstergesi** sayılmalı, kesin ölçüsü değil.
Çeviriyi yapan LLM, gold değerlendirmesinde karşılaştırılan Gemini ile aynı aileden.

## 4. XLM-RoBERTa ince ayarı (Google Colab, T4 GPU)

Eğitim `train_xlmr.ipynb` ile Colab'da yapılır (lokalde GPU yok). Notebook, `split.py` (film
bölmesi) ve `xlmr_text.py` (baş+son kırpma, etiket eşlemesi) dosyalarını **birebir** taşır;
`tests/test_notebook.py` bu eşleşmeyi denetler. Bu iki dosyayı değiştirirsen notebook'taki
"Ortak kod" hücresini de güncelle.

**Ayarlar:** `xlm-roberta-base`, 3 sınıf, `max_length` 256 (uzun yorumlarda baştan ~%25, kalanı
sondan), fp16, 3 epoch, lr 2e-5, batch 16, warmup %10, sınıf ağırlıklı loss. En iyi checkpoint
validation macro-F1'e göre seçilir (en iyi + son checkpoint tutulur, `save_total_limit=2`).

**Varsayılan mod `DATA_SOURCE = "upload"`, Drive kullanılmaz:** veri `/content/data`'ya yüklenir,
checkpoint'ler `/content/checkpoints/xlmr` altına yazılır. Oturum koparsa `/content` silinir ve eğitim
baştan başlar. Kalıcı checkpoint istenirse isteğe bağlı `DATA_SOURCE = "drive"` modu var: veri ve
checkpoint'ler `MyDrive/movie-reviews-ml/` altında tutulur, Drive'da ~8 GB boş yer gerekir.

1. Lokalde güncel veriyi üret: `python -m export_dataset` (gerekirse `python -m train_baseline`).
2. [colab.research.google.com](https://colab.research.google.com) → *File → Upload notebook* →
   `ml/train_xlmr.ipynb`.
3. **Runtime → Change runtime type → T4 GPU** → *Save*.
4. **Runtime → Run all.** 5. hücre bir dosya seçici açar: `ml/data/dataset.csv` dosyasını seç
   (+ varsa `gold_300.csv`, `heldout_gemini.csv`, `turkish_eval.csv`; hepsini aynı anda seçebilirsin).
   Drive izni **istenmez**. Tahmini toplam süre ~35–50 dk; eğitim kısmı ~25–40 dk.
   - Sekmeyi açık tut; oturum koparsa dosyaları yeniden yükleyip *Run all* (eğitim baştan).
   - Yalnızca *Runtime → Restart session* yapıldıysa `/content` durur; *Run all* ile eğitim son
     checkpoint'ten devam eder (sıfırdan istersen `RESUME = False`).
5. 10. hücre en iyi modeli `/content/xlmr.zip` olarak paketler (~1 GB). Zip'in kökünde model,
   tokenizer, `config.json`, `label_map.json` ve `training_info.json` bulunur.
6. 11. hücre zip'i `files.download` ile tarayıcıya indirir. İndirme başlamazsa sol paneldeki
   *Files* → `/content/xlmr.zip` → sağ tık → *Download*. **Oturumu kapatmadan önce indir.**
7. Lokalde zip'i `ml/models/xlmr/` klasörüne aç ve değerlendir (`models/` `.gitignore`'da):

```powershell
Expand-Archive xlmr.zip -DestinationPath models\xlmr -Force
python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-xlmr.txt
python -m evaluate --model tfidf_lr xlmr
```

`results.md`'de TF-IDF, XLM-R, puan baseline'ı ve (gold varsa) Gemini yan yana yer alır. XLM-R CPU'da
çalışır; süreler CPU içindir. Model başka bir `dataset.csv` ile eğitildiyse (`n_train` farklıysa)
rapor uyarı verir.

**Lokal duman testi** (GPU'suz; küçük model, 64 yorum, 2 adım; ~30 sn):

```powershell
$env:XLMR_SMOKE_TEST = "1"; $env:XLMR_WORK_DIR = "$env:TEMP\xlmr_smoke"
python -c "import nbformat; from nbclient import NotebookClient; nb = nbformat.read('train_xlmr.ipynb', 4); NotebookClient(nb, timeout=900).execute(); print('OK')"
```

**Backend'de kullanım:** eğitilen modeller backend'de `SENTIMENT_PROVIDER=local_xlmr` ya da
`local_tfidf` ile Gemini yerine kullanılabilir ([backend/README.md → Yerel model](../backend/README.md#yerel-model-isteğe-bağlı)).
Backend `xlmr_text.py`'nin kodlamasını `backend/app/services/sentiment/xlmr_text.py`'de taşır;
`backend/tests/test_xlmr_text.py` ikisinin aynı çıktıyı verdiğini denetler.

## Testler

```powershell
python -m pytest
python -m ruff check .
```

Testler DB'ye bağlanmaz. `tests/test_evaluate_xlmr.py` torch + transformers kurulu değilse atlanır
(`requirements-xlmr.txt`).

## Repo kuralları

- `data/*.xlsx` ve `data/*.csv` repoda tutulur (tekrarlanabilirlik); **istisna:** büyük ve
  yeniden üretilebilir `data/dataset.csv`, `data/dataset_meta.json`, `data/heldout_gemini.csv`
  `.gitignore`'da. `results.md` repoda tutulur.
- Model dosyaları (`*.joblib`, `checkpoints/`, `models/`) ve `venv/` `.gitignore`'da.
