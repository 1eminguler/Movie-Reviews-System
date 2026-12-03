import importlib.util

from app.core.config import BACKEND_DIR
from app.services.sentiment.xlmr_text import HEAD_FRACTION, MAX_LENGTH, encode_head_tail

ML_XLMR_TEXT = BACKEND_DIR.parent / "ml" / "xlmr_text.py"


class FakeTokenizer:
    """ml/tests/test_notebook.py'deki ile aynı: metin = boşlukla ayrılmış token id'leri."""

    cls_token_id = -1
    sep_token_id = -2

    def __call__(self, text, add_special_tokens=True):
        assert add_special_tokens is False
        return {"input_ids": [int(w) for w in text.split()]}


def numbers(n):
    return " ".join(str(i) for i in range(n))


def test_short_text_is_kept_whole():
    assert encode_head_tail(FakeTokenizer(), "1 2 3", max_length=10) == [-1, 1, 2, 3, -2]


def test_long_text_keeps_quarter_head_and_rest_tail():
    ids = encode_head_tail(FakeTokenizer(), numbers(300), max_length=10)

    assert ids == [-1, 0, 1, 294, 295, 296, 297, 298, 299, -2]


def test_exact_fit_is_not_cut():
    assert encode_head_tail(FakeTokenizer(), numbers(8), max_length=10) == [-1, *range(8), -2]


def test_defaults_match_training():
    assert MAX_LENGTH == 256
    assert HEAD_FRACTION == 0.25


def test_same_output_as_ml_xlmr_text():
    spec = importlib.util.spec_from_file_location("ml_xlmr_text", ML_XLMR_TEXT)
    ml = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ml)

    assert (ml.MAX_LENGTH, ml.HEAD_FRACTION) == (MAX_LENGTH, HEAD_FRACTION)
    tokenizer = FakeTokenizer()
    for max_length in (3, 4, 10, 17, 256):
        for n in (0, 1, max_length - 3, max_length - 2, max_length - 1, max_length * 3 + 7):
            text = numbers(max(n, 0))
            assert encode_head_tail(tokenizer, text, max_length) == ml.encode_head_tail(
                tokenizer, text, max_length
            ), (max_length, n)
