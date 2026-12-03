# Yerel duygu modeli — değerlendirme sonuçları

> `python -m evaluate` tarafından üretilir; her çalıştırmada baştan yazılır.

- **Çalıştırma:** 2026-12-03T19:59:45+03:00 — CPU: AMD64 Family 23 Model 104 Stepping 1, AuthenticAMD
- **Veri tarihi (export):** 2026-12-02T00:45:58+03:00 — DB'de done: 13760
- **dataset.csv:** 12067 yorum, 3856 film (held-out filmlerden çıkarılan: 1693)
- **Bölme (film bazında, random_state=42):** train 10790 yorum / 3439 film; validation 1277 yorum / 417 film
- **Sınıf dağılımı (dataset.csv):** positive: 7988, neutral: 1748, negative: 2331
- **Gold:** 300; **Türkçe:** 100
- **Model `tfidf_lr`:** eğitim 2026-12-02T00:46:27+03:00, train 10790
- **Model `xlmr`:** eğitim 2026-12-02T20:49:30+00:00, train 10790

## Özet

| Test seti | Yöntem | n | Accuracy | Macro-F1 | ms/yorum (toplu) | ms/yorum (tekil, medyan) |
| --- | --- | --- | --- | --- | --- | --- |
| Validation (Gemini etiketi = doğru) | tfidf_lr | 1277 | 79.6% | 0.679 | 0.382 | 3.295 |
| Validation (Gemini etiketi = doğru) | xlmr | 1277 | 86.4% | 0.781 | 206.104 | 199.480 |
| Validation (Gemini etiketi = doğru) | puan etiketi (baseline) | 1277 | 79.3% | 0.699 | — | — |
| Gold 300 (manuel etiket = doğru) | tfidf_lr | 300 | 74.7% | 0.708 | 0.372 | 3.375 |
| Gold 300 (manuel etiket = doğru) | xlmr | 300 | 77.7% | 0.750 | 205.936 | 204.330 |
| Gold 300 (manuel etiket = doğru) | Gemini (baseline) | 300 | 80.3% | 0.764 | — | — |
| Gold 300 (manuel etiket = doğru) | puan etiketi (baseline) | 300 | 75.0% | 0.739 | — | — |
| Türkçe değerlendirme | tfidf_lr | 100 | 51.0% | 0.376 | 0.293 | 3.483 |
| Türkçe değerlendirme | xlmr | 100 | 69.0% | 0.656 | 202.988 | 198.866 |

Baseline'lar model değildir: *puan etiketi* = 1-2 negative, 3 neutral, 4-5 positive; *Gemini* = Gemini'nin etiketi (yalnızca gold setinde; analizi bitmemiş yorumlar hariç). Model süreleri CPU'da ölçülür.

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

## Gold 300 (manuel etiket = doğru)

### tfidf_lr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.750 | 0.905 | 0.820 | 116 |
| neutral | 0.633 | 0.449 | 0.525 | 69 |
| negative | 0.793 | 0.765 | 0.779 | 115 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 105 | 6 | 5 |
| neutral | 20 | 31 | 18 |
| negative | 15 | 12 | 88 |

### xlmr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.828 | 0.871 | 0.849 | 116 |
| neutral | 0.571 | 0.580 | 0.576 | 69 |
| negative | 0.852 | 0.800 | 0.825 | 115 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 101 | 13 | 2 |
| neutral | 15 | 40 | 14 |
| negative | 6 | 17 | 92 |

### Gemini (baseline)

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.820 | 0.905 | 0.861 | 116 |
| neutral | 0.654 | 0.493 | 0.562 | 69 |
| negative | 0.850 | 0.887 | 0.868 | 115 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 105 | 9 | 2 |
| neutral | 19 | 34 | 16 |
| negative | 4 | 9 | 102 |

### puan etiketi (baseline)

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.910 | 0.784 | 0.843 | 116 |
| neutral | 0.500 | 0.725 | 0.592 | 69 |
| negative | 0.840 | 0.730 | 0.781 | 115 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 91 | 21 | 4 |
| neutral | 7 | 50 | 12 |
| negative | 2 | 29 | 84 |

## Türkçe değerlendirme

### tfidf_lr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.508 | 0.846 | 0.635 | 39 |
| neutral | 0.000 | 0.000 | 0.000 | 23 |
| negative | 0.514 | 0.474 | 0.493 | 38 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 33 | 0 | 6 |
| neutral | 12 | 0 | 11 |
| negative | 20 | 0 | 18 |

### xlmr

| Sınıf | Precision | Recall | F1 | Destek |
| --- | --- | --- | --- | --- |
| positive | 0.721 | 0.795 | 0.756 | 39 |
| neutral | 0.500 | 0.435 | 0.465 | 23 |
| negative | 0.757 | 0.737 | 0.747 | 38 |

Karışıklık matrisi (satır = gerçek, sütun = tahmin):

| gerçek \ tahmin | positive | neutral | negative |
| --- | --- | --- | --- |
| positive | 31 | 5 | 3 |
| neutral | 7 | 10 | 6 |
| negative | 5 | 5 | 28 |

## Ek karşılaştırmalar

| Karşılaştırma | n | Uyum (accuracy) | Macro-F1 | Cohen's kappa |
| --- | --- | --- | --- | --- |
| Gemini vs gold | 300 | 80.3% | 0.764 | 0.694 |
| Puan etiketi vs gold | 300 | 75.0% | 0.739 | 0.625 |

Gemini etiketi olan gold yorum: 300 / 300 (analizi bitmemiş olanlar hariç). Puan etiketi: 1-2 negative, 3 neutral, 4-5 positive.
