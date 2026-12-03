# Yerel duygu modeli — değerlendirme sonuçları

> `python -m evaluate` tarafından üretilir; her çalıştırmada baştan yazılır.

- **Çalıştırma:** 2026-12-03T16:21:44+03:00 — CPU: AMD64 Family 23 Model 104 Stepping 1, AuthenticAMD
- **Veri tarihi (export):** 2026-12-02T00:45:58+03:00 — DB'de done: 13760
- **dataset.csv:** 12067 yorum, 3856 film (held-out filmlerden çıkarılan: 1693)
- **Bölme (film bazında, random_state=42):** train 10790 yorum / 3439 film; validation 1277 yorum / 417 film
- **Sınıf dağılımı (dataset.csv):** positive: 7988, neutral: 1748, negative: 2331
- **Gold:** yok; **Türkçe:** yok
- **Model `tfidf_lr`:** eğitim 2026-12-02T00:46:27+03:00, train 10790
- **Model `xlmr`:** eğitim 2026-12-02T20:49:30+00:00, train 10790

## Özet

| Test seti | Yöntem | n | Accuracy | Macro-F1 | ms/yorum (toplu) | ms/yorum (tekil, medyan) |
| --- | --- | --- | --- | --- | --- | --- |
| Validation (Gemini etiketi = doğru) | tfidf_lr | 1277 | 79.6% | 0.679 | 0.474 | 3.457 |
| Validation (Gemini etiketi = doğru) | xlmr | 1277 | 86.4% | 0.781 | 232.505 | 215.859 |
| Validation (Gemini etiketi = doğru) | puan etiketi (baseline) | 1277 | 79.3% | 0.699 | — | — |

Baseline'lar model değildir: *puan etiketi* = 1-2 negative, 3 neutral, 4-5 positive; *Gemini* = Gemini'nin etiketi (yalnızca gold setinde; analizi bitmemiş yorumlar hariç). Model süreleri CPU'da ölçülür.

_Gold 300 — `gold_300.csv` yok; **etiketleme bekleniyor**._

_Türkçe değerlendirme — `turkish_eval.csv` yok; atlandı._

## Validation (Gemini etiketi = doğru)

### tfidf_lr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.882 | 0.901 | 0.891 | 870 |
| neutral | 0.488 | 0.411 | 0.446 | 192 |
| negative | 0.681 | 0.716 | 0.698 | 215 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 784 | 53 | 33 |
| neutral | 74 | 79 | 39 |
| negative | 31 | 30 | 154 |

### xlmr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.950 | 0.931 | 0.940 | 870 |
| neutral | 0.570 | 0.615 | 0.591 | 192 |
| negative | 0.806 | 0.814 | 0.810 | 215 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 810 | 54 | 6 |
| neutral | 38 | 118 | 36 |
| negative | 5 | 35 | 175 |

### puan etiketi (baseline)

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.945 | 0.871 | 0.907 | 870 |
| neutral | 0.403 | 0.714 | 0.515 | 192 |
| negative | 0.874 | 0.549 | 0.674 | 215 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 758 | 109 | 3 |
| neutral | 41 | 137 | 14 |
| negative | 3 | 94 | 118 |

## Ek karşılaştırmalar

| Karşılaştırma | n | Uyum (accuracy) | Macro-F1 | Cohen's kappa |
| --- | --- | --- | --- | --- |
| Validation: puan etiketi vs Gemini | 1277 | 79.3% | 0.699 | 0.598 |

Gold henüz yok; bunun yerine validation'da puandan türetilen etiket (1-2 negative, 3 neutral, 4-5 positive) Gemini etiketiyle karşılaştırıldı (Gemini = satır).

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.945 | 0.871 | 0.907 | 870 |
| neutral | 0.403 | 0.714 | 0.515 | 192 |
| negative | 0.874 | 0.549 | 0.674 | 215 |

Karışıklık matrisi (satır = Gemini, sütun = tahmin):

| Gemini \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 758 | 109 | 3 |
| neutral | 41 | 137 | 14 |
| negative | 3 | 94 | 118 |
