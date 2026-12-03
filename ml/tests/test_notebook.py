import ast
import json
import os
import re
from pathlib import Path

from annotation_io import ML_DIR
from split import is_validation_movie
from xlmr_text import encode_head_tail

NOTEBOOK = ML_DIR / "train_xlmr.ipynb"


def cells(kind):
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == kind]


class FakeTokenizer:
    cls_token_id = -1
    sep_token_id = -2

    def __call__(self, text, add_special_tokens=True):
        assert add_special_tokens is False
        return {"input_ids": [int(w) for w in text.split()]}


def test_head_tail_keeps_short_text_whole():
    assert encode_head_tail(FakeTokenizer(), "1 2 3", max_length=10) == [-1, 1, 2, 3, -2]


def test_head_tail_keeps_quarter_head_and_rest_tail():
    text = " ".join(str(i) for i in range(300))

    ids = encode_head_tail(FakeTokenizer(), text, max_length=10)

    # gövde bütçesi 8: baştan int(8 * 0.25) = 2, sondan 6
    assert ids == [-1, 0, 1, 294, 295, 296, 297, 298, 299, -2]


def test_head_tail_exact_fit_is_not_cut():
    text = " ".join(str(i) for i in range(8))

    assert encode_head_tail(FakeTokenizer(), text, max_length=10) == [-1, *range(8), -2]


def test_notebook_is_valid_and_code_compiles():
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))

    assert nb["nbformat"] == 4
    for source in cells("code"):
        ast.parse(source)
    assert all(c.get("outputs") == [] for c in nb["cells"] if c["cell_type"] == "code")


def test_notebook_carries_shared_code_verbatim():
    common = "\n".join(cells("code"))

    for name in ("split.py", "xlmr_text.py"):
        assert (ML_DIR / name).read_text(encoding="utf-8").strip() in common, name


def test_notebook_split_matches_dataset_split():
    namespace = {}
    shared = next(c for c in cells("code") if "def is_validation_movie" in c)
    exec(shared, namespace)

    for movie_id in range(1, 3000):
        assert namespace["is_validation_movie"](movie_id) == is_validation_movie(movie_id)


def test_notebook_hyperparameters():
    code = "\n".join(cells("code"))

    for setting in (
        'MODEL_NAME = "FacebookAI/xlm-roberta-base"',
        "MAX_LENGTH = 256",
        "EPOCHS = 3",
        "LEARNING_RATE = 2e-5",
        "BATCH_SIZE = 16",
        "WARMUP = 0.1",
        'metric_for_best_model="macro_f1"',
        "fp16=torch.cuda.is_available()",
        "compute_loss_func=weighted_loss",
    ):
        assert setting in code, setting


def settings_in_colab(**overrides):
    source = next(c for c in cells("code") if 'DATA_SOURCE = "upload"' in c)
    for name, value in overrides.items():
        source = re.sub(rf"^{name} = .*$", f"{name} = {value!r}", source, flags=re.M)
    namespace = {"IN_COLAB": True, "SMOKE_TEST": False, "os": os}
    exec(source, namespace)
    return namespace


def test_notebook_defaults_to_upload_without_drive():
    settings = settings_in_colab()

    assert settings["DATA_SOURCE"] == "upload"
    assert settings["DATA_DIR"] == Path("/content/data")
    assert settings["CHECKPOINT_DIR"] == Path("/content/checkpoints/xlmr")


def test_notebook_drive_mode_stays_available():
    settings = settings_in_colab(DATA_SOURCE="drive")

    assert settings["DATA_DIR"] == settings["DRIVE_DIR"] / "data"
    assert settings["CHECKPOINT_DIR"] == settings["DRIVE_DIR"] / "checkpoints" / "xlmr"


def test_notebook_mounts_drive_only_in_drive_mode_and_downloads_zip():
    code = "\n".join(cells("code"))

    for line in code.splitlines():
        if "drive.mount(" in line or ("shutil.copy" in line and "DRIVE_DIR" in line):
            previous = code[: code.index(line)].rstrip().splitlines()[-1]
            assert 'if DATA_SOURCE == "drive":' in previous, line
    assert "save_total_limit=2" in code
    assert "files.download(zip_path)" in code


def test_notebook_pins_match_requirements():
    code = "\n".join(cells("code"))
    pinned = re.search(r"PINNED = \[(.*?)\]", code, re.S).group(1)
    requirements = (ML_DIR / "requirements.txt").read_text(encoding="utf-8") + (
        ML_DIR / "requirements-xlmr.txt"
    ).read_text(encoding="utf-8")

    for pin in re.findall(r'"([^"]+)"', pinned):
        assert pin in requirements, pin
    assert "torch" not in pinned
