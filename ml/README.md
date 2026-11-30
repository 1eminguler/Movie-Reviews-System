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

## Testler

```powershell
python -m pytest
python -m ruff check .
```

Testler DB'ye bağlanmaz.

## Repo kuralları

- `data/*.xlsx` ve `data/*.csv` repoda tutulur (tekrarlanabilirlik).
- Model dosyaları (`*.joblib`, `checkpoints/`, `models/`) ve `venv/` `.gitignore`'da.
