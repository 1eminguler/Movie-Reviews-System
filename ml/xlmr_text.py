"""XLM-R için etiket eşlemesi ve baş+son kırpmalı kodlama (yalnızca standart kütüphane).

train_xlmr.ipynb bu dosyanın içeriğini AYNEN taşır (tests/test_notebook.py denetler); eğitim
(Colab) ve CPU çıkarımı (evaluate.py) aynı kodlamayı kullanır.
"""

LABEL2ID = {"negative": 0, "neutral": 1, "positive": 2}
ID2LABEL = {i: label for label, i in LABEL2ID.items()}
MAX_LENGTH = 256
HEAD_FRACTION = 0.25


def encode_head_tail(
    tokenizer, text: str, max_length: int = MAX_LENGTH, head_fraction: float = HEAD_FRACTION
) -> list[int]:
    """<s> + gövde + </s>; gövde sığmıyorsa başından ~%25, kalanı sonundan alınır.

    Uzun yorumlarda kanaat çoğu zaman sonda (ör. "sonuç olarak...") yazıldığı için yalnızca baştan
    kırpmak yerine baş+son tutulur (Sun ve ark., 2019).
    """
    ids = tokenizer(text, add_special_tokens=False)["input_ids"]
    budget = max_length - 2
    if len(ids) > budget:
        head = int(budget * head_fraction)
        ids = ids[:head] + ids[len(ids) - (budget - head) :]
    return [tokenizer.cls_token_id, *ids, tokenizer.sep_token_id]
