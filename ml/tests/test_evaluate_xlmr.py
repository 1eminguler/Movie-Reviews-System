import json
import random

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
tokenizers = pytest.importorskip("tokenizers")

from dataset import DatasetRow, split_by_movie, write_dataset  # noqa: E402
from evaluate import XlmrModel, main  # noqa: E402
from xlmr_text import ID2LABEL, LABEL2ID  # noqa: E402

SPECIALS = ["<s>", "<pad>", "</s>", "<unk>"]
WORDS = ["great", "okay", "awful", "movie", "plot", "acting"]


def make_fake_xlmr(path, favored_label, n_train=123):
    """Küçük, rastgele XLM-R: sınıflandırıcı her zaman `favored_label`'ı seçer."""
    vocab = {token: i for i, token in enumerate(SPECIALS + WORDS)}
    backend = tokenizers.Tokenizer(tokenizers.models.WordLevel(vocab, unk_token="<unk>"))
    backend.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tokenizer = transformers.PreTrainedTokenizerFast(
        tokenizer_object=backend,
        bos_token="<s>",
        cls_token="<s>",
        eos_token="</s>",
        sep_token="</s>",
        pad_token="<pad>",
        unk_token="<unk>",
    )
    config = transformers.XLMRobertaConfig(
        vocab_size=len(vocab),
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=40,
        pad_token_id=vocab["<pad>"],
        num_labels=3,
        id2label=ID2LABEL,
        label2id=LABEL2ID,
    )
    torch.manual_seed(0)
    model = transformers.XLMRobertaForSequenceClassification(config)
    with torch.no_grad():
        model.classifier.out_proj.weight.zero_()
        model.classifier.out_proj.bias.copy_(torch.tensor([0.0, 0.0, 0.0]))
        model.classifier.out_proj.bias[LABEL2ID[favored_label]] = 10.0
    model.save_pretrained(path)
    tokenizer.save_pretrained(path)
    label_map = {"label2id": LABEL2ID, "id2label": {str(i): v for i, v in ID2LABEL.items()}}
    (path / "label_map.json").write_text(json.dumps(label_map), encoding="utf-8")
    info = {"trained_at": "2026-12-01T10:00:00+03:00", "n_train": n_train, "max_length": 16}
    (path / "training_info.json").write_text(json.dumps(info), encoding="utf-8")


def make_dataset(n=200):
    rng = random.Random(0)
    labels = ["positive", "neutral", "negative"]
    return [
        DatasetRow(i, i, " ".join(rng.choices(WORDS, k=40)), 3, rng.choice(labels), 0.9)
        for i in range(1, n + 1)
    ]


def test_xlmr_model_predicts_on_cpu_with_long_texts(tmp_path):
    make_fake_xlmr(tmp_path / "xlmr", "neutral")
    model = XlmrModel(tmp_path / "xlmr", batch_size=4)

    predictions = model.predict(["great movie", " ".join(["plot"] * 500), "awful", "okay acting"])

    assert predictions == ["neutral"] * 4
    assert model.max_length == 16


def test_evaluate_with_xlmr_model_folder(tmp_path):
    data_dir, models_dir = tmp_path / "data", tmp_path / "models"
    rows = make_dataset()
    write_dataset(data_dir / "dataset.csv", rows)
    make_fake_xlmr(models_dir / "xlmr", "negative")
    output = tmp_path / "results.md"

    args = ["--model", "xlmr", "--data-dir", str(data_dir), "--models-dir", str(models_dir)]
    assert main([*args, "--output", str(output)]) == 0

    # Model hep "negative" der: accuracy = validation'daki negative oranı.
    validation = split_by_movie(rows)[1]
    negatives = sum(r.sentiment_label == "negative" for r in validation)
    report = output.read_text(encoding="utf-8")
    expected = (
        f"| Validation (Gemini etiketi = doğru) | xlmr | {len(validation)} "
        f"| {negatives / len(validation):.1%} |"
    )
    assert expected in report
    assert "| Validation (Gemini etiketi = doğru) | puan etiketi (baseline) |" in report
    assert "train 123 ⚠" in report
    assert "train_xlmr.ipynb" in report


def test_evaluate_reports_missing_xlmr_folder(tmp_path, capsys):
    write_dataset(tmp_path / "dataset.csv", make_dataset(20))

    assert (
        main(["--model", "xlmr", "--data-dir", str(tmp_path), "--models-dir", str(tmp_path)]) == 1
    )
    assert "train_xlmr.ipynb" in capsys.readouterr().out
