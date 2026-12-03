"""XLM-R baş+son kırpmalı kodlama: eğitimdeki ml/xlmr_text.py ile aynı davranış.

Backend ml/ klasörünü import etmez (ayrı ortam); eşdeğerlik tests/test_xlmr_text.py ile denetlenir.
"""

MAX_LENGTH = 256
HEAD_FRACTION = 0.25


def encode_head_tail(
    tokenizer, text: str, max_length: int = MAX_LENGTH, head_fraction: float = HEAD_FRACTION
) -> list[int]:
    """<s> + gövde + </s>; gövde sığmıyorsa başından ~%25, kalanı sonundan alınır."""
    ids = tokenizer(text, add_special_tokens=False)["input_ids"]
    budget = max_length - 2
    if len(ids) > budget:
        head = int(budget * head_fraction)
        ids = ids[:head] + ids[len(ids) - (budget - head) :]
    return [tokenizer.cls_token_id, *ids, tokenizer.sep_token_id]
