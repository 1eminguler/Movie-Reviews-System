import csv

import pytest
from openpyxl import load_workbook

from agreement import cohen_kappa, confusion_matrix, main, percent_agreement
from annotation_io import LABEL_SHEET, AnnotationRow, write_annotation_workbook


def test_kappa_known_example():
    # Klasik 2x2 örnek (50 öğe): ikisi de evet 20, A evet/B hayır 5, A hayır/B evet 10,
    # ikisi de hayır 15 → p_o = 0.70, p_e = 0.50, kappa = 0.40.
    a = ["yes"] * 20 + ["yes"] * 5 + ["no"] * 10 + ["no"] * 15
    b = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15

    assert percent_agreement(a, b) == pytest.approx(0.70)
    assert cohen_kappa(a, b) == pytest.approx(0.40)


def test_kappa_three_classes_hand_computed():
    # p_o = 7/10; A: pos 4, neu 3, neg 3; B: pos 4, neu 2, neg 4
    # p_e = (16 + 6 + 12) / 100 = 0.34 → kappa = (0.70 - 0.34) / 0.66
    a = ["positive"] * 4 + ["neutral"] * 3 + ["negative"] * 3
    b = ["positive", "positive", "positive", "neutral"]
    b += ["neutral", "negative", "positive"]
    b += ["negative", "negative", "negative"]

    assert percent_agreement(a, b) == pytest.approx(0.70)
    assert cohen_kappa(a, b) == pytest.approx(0.36 / 0.66)


def test_kappa_perfect_and_chance_level():
    assert cohen_kappa(["positive", "negative"], ["positive", "negative"]) == pytest.approx(1.0)
    assert cohen_kappa(["neutral"] * 3, ["neutral"] * 3) == pytest.approx(1.0)
    assert cohen_kappa(["positive", "negative"], ["negative", "positive"]) == pytest.approx(-1.0)


def test_confusion_matrix_rows_are_a_columns_are_b():
    matrix = confusion_matrix(
        ["positive", "positive", "neutral"], ["positive", "negative", "neutral"]
    )

    assert matrix["positive"] == {"positive": 1, "neutral": 0, "negative": 1}
    assert matrix["neutral"] == {"positive": 0, "neutral": 1, "negative": 0}
    assert matrix["negative"] == {"positive": 0, "neutral": 0, "negative": 0}


TEXTS = {1: "Harika", 2: "Fena değil", 3: "Berbat", 4: "İdare eder"}


def write(path, labels, notes=None, ids=None):
    notes = notes or {}
    ids = ids if ids is not None else list(reversed(TEXTS))
    rows = [AnnotationRow(i, TEXTS[i], labels.get(i), notes.get(i)) for i in ids]
    write_annotation_workbook(path, rows)


@pytest.fixture
def files(tmp_path):
    # A dört yorumun hepsini, B yalnızca 1, 2, 4'ü etiketler (ortak küme = 3 yorum).
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "Neutral ", 3: "negative", 4: "neutral"}, {4: "kararsız"})
    write(b, {1: "positive", 2: "positive", 4: "negative"}, ids=[4, 1, 2])
    return tmp_path, a, b


def run(tmp_path, a, b):
    return main(["--a", str(a), "--b", str(b), "--out-dir", str(tmp_path)])


def read_gold(tmp_path):
    with open(tmp_path / "gold_300.csv", encoding="utf-8", newline="") as f:
        return {int(row["id"]): row for row in csv.DictReader(f)}


def test_disagreements_and_unresolved_gold(files, capsys):
    tmp_path, a, b = files

    assert run(tmp_path, a, b) == 0

    out = capsys.readouterr().out
    assert "kappa" in out.lower()
    assert "Ortak yorum: 3 (A: 4, B: 3)" in out
    assert "33.3%" in out
    sheet = load_workbook(tmp_path / "disagreements.xlsx")["Anlaşmazlıklar"]
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0][:7] == (
        "id",
        "review_text",
        "label_A",
        "label_B",
        "not_A",
        "not_B",
        "final_label",
    )
    assert [(r[0], r[2], r[3], r[4]) for r in rows[1:]] == [
        (2, "neutral", "positive", None),
        (4, "neutral", "negative", "kararsız"),
    ]
    gold = read_gold(tmp_path)
    assert sorted(gold) == [1, 2, 3, 4]
    assert gold[1]["label"] == "positive" and gold[1]["source"] == "agreed"
    assert gold[2]["label"] == "" and gold[2]["source"] == "unresolved"
    assert gold[3]["label"] == "negative" and gold[3]["source"] == "single"
    assert gold[3]["review_text"] == "Berbat"


def test_adjudicated_final_labels_are_used_and_preserved(files):
    tmp_path, a, b = files
    run(tmp_path, a, b)
    workbook = load_workbook(tmp_path / "disagreements.xlsx")
    sheet = workbook["Anlaşmazlıklar"]
    for row in sheet.iter_rows(min_row=2):
        row[6].value = {2: "Neutral", 4: "negative"}[row[0].value]
    workbook.save(tmp_path / "disagreements.xlsx")

    assert run(tmp_path, a, b) == 0

    gold = read_gold(tmp_path)
    assert {i: (g["label"], g["source"]) for i, g in gold.items()} == {
        1: ("positive", "agreed"),
        2: ("neutral", "adjudicated"),
        3: ("negative", "single"),
        4: ("negative", "adjudicated"),
    }
    rewritten = load_workbook(tmp_path / "disagreements.xlsx")["Anlaşmazlıklar"]
    assert [r[6] for r in rewritten.iter_rows(min_row=2, values_only=True)] == [
        "neutral",
        "negative",
    ]


def test_missing_label_fails(tmp_path):
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "neutral", 3: "negative"})
    write(b, {1: "positive", 2: "neutral", 3: "negative", 4: "neutral"})

    assert run(tmp_path, a, b) == 1
    assert not (tmp_path / "gold_300.csv").exists()


def test_invalid_label_fails(tmp_path):
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "neutral", 3: "negative", 4: "mixed"})
    write(b, {1: "positive", 2: "neutral", 3: "negative", 4: "neutral"})

    assert run(tmp_path, a, b) == 1


def test_metrics_use_only_common_reviews(tmp_path, capsys):
    # Yalnız A'daki 3 numaralı yorum metriklere girmez: ortak 1, 2, 4'te tam uyum → kappa 1.
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "neutral", 3: "negative", 4: "negative"})
    write(b, {1: "positive", 2: "neutral", 4: "negative"}, ids=[1, 2, 4])

    assert run(tmp_path, a, b) == 0

    out = capsys.readouterr().out
    assert "100.0%" in out
    assert "Cohen's kappa: 1.000" in out
    assert "Anlaşmazlık: 0" in out


def test_b_review_missing_from_a_fails(tmp_path):
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "neutral"}, ids=[1, 2])
    write(b, {1: "positive", 3: "negative"}, ids=[1, 3])

    assert run(tmp_path, a, b) == 1
    assert not (tmp_path / "gold_300.csv").exists()


def test_missing_label_in_b_fails(tmp_path):
    a, b = tmp_path / "annotation_A.xlsx", tmp_path / "annotation_B.xlsx"
    write(a, {1: "positive", 2: "neutral", 3: "negative", 4: "neutral"})
    write(b, {1: "positive"}, ids=[1, 2])

    assert run(tmp_path, a, b) == 1


def test_label_sheet_name_is_shared(tmp_path):
    path = tmp_path / "x.xlsx"
    write(path, {})

    assert LABEL_SHEET in load_workbook(path).sheetnames
