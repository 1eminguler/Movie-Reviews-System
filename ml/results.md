# Yerel duygu modeli — değerlendirme sonuçları

> `python -m evaluate` tarafından üretilir; her çalıştırmada baştan yazılır.

- **Çalıştırma:** 2026-11-30T18:58:35+03:00 — CPU: AMD64 Family 23 Model 104 Stepping 1, AuthenticAMD
- **Veri tarihi (export):** 2026-11-30T18:39:17+03:00 — DB'de done: 4853, pending: 8907
- **dataset.csv:** 3730 yorum, 451 film (held-out filmlerden çıkarılan: 1123)
- **Bölme (film bazında, random_state=42):** train 3301 yorum / 399 film; validation 429 yorum / 52 film
- **Sınıf dağılımı (dataset.csv):** positive: 2512, neutral: 450, negative: 768
- **Gold:** yok; **Türkçe:** yok
- **Model `tfidf_lr`:** eğitim 2026-11-30T18:39:21+03:00, train 3301

## Özet

| Test seti | Yöntem | n | Accuracy | Macro-F1 | ms/yorum (toplu) | ms/yorum (tekil, medyan) |
| --- | --- | --- | --- | --- | --- | --- |
| Validation (Gemini etiketi = doğru) | tfidf_lr | 429 | 77.2% | 0.589 | 0.267 | 1.937 |
| Validation (Gemini etiketi = doğru) | puan etiketi (baseline) | 429 | 78.6% | 0.664 | — | — |

Baseline'lar model değildir: *puan etiketi* = 1-2 negative, 3 neutral, 4-5 positive; *Gemini* = Gemini'nin etiketi (yalnızca gold setinde; analizi bitmemiş yorumlar hariç). Model süreleri CPU'da ölçülür.

_Gold 300 — `gold_300.csv` yok; **etiketleme bekleniyor**._

_Türkçe değerlendirme — `turkish_eval.csv` yok; atlandı._

## Validation (Gemini etiketi = doğru)

### tfidf_lr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.856 | 0.899 | 0.877 | 297 |
| neutral | 0.345 | 0.192 | 0.247 | 52 |
| negative | 0.614 | 0.675 | 0.643 | 80 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 267 | 12 | 18 |
| neutral | 26 | 10 | 16 |
| negative | 19 | 7 | 54 |

### puan etiketi (baseline)

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.936 | 0.886 | 0.910 | 297 |
| neutral | 0.314 | 0.615 | 0.416 | 52 |
| negative | 0.913 | 0.525 | 0.667 | 80 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 263 | 33 | 1 |
| neutral | 17 | 32 | 3 |
| negative | 1 | 37 | 42 |

## Ek karşılaştırmalar

| Karşılaştırma | n | Uyum (accuracy) | Macro-F1 | Cohen's kappa |
| --- | --- | --- | --- | --- |
| Validation: puan etiketi vs Gemini | 429 | 78.6% | 0.664 | 0.569 |

Gold henüz yok; bunun yerine validation'da puandan türetilen etiket (1-2 negative, 3 neutral, 4-5 positive) Gemini etiketiyle karşılaştırıldı (Gemini = satır).

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.936 | 0.886 | 0.910 | 297 |
| neutral | 0.314 | 0.615 | 0.416 | 52 |
| negative | 0.913 | 0.525 | 0.667 | 80 |

Karışıklık matrisi (satır = Gemini, sütun = tahmin):

| Gemini \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 263 | 33 | 1 |
| neutral | 17 | 32 | 3 |
| negative | 1 | 37 | 42 |
