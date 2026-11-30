import json
import random
from collections import Counter

import pytest
from openpyxl import load_workbook

from annotation_io import (
    LABEL_SHEET,
    LABELS,
    AnnotationRow,
    read_annotation_workbook,
    write_annotation_workbook,
)
from sample_for_annotation import (
    Review,
    main,
    rating_bucket,
    stratified_sample,
    stratified_subset,
    write_outputs,
)


def make_reviews(n_movies=200, per_movie=8, seed=0):
    rng = random.Random(seed)
    reviews = []
    for movie_id in range(1, n_movies + 1):
        for _ in range(per_movie):
            review_id = len(reviews) + 1
            reviews.append(Review(review_id, movie_id, rng.randint(1, 5), f"yorum {review_id}"))
    return reviews


@pytest.mark.parametrize(
    ("rating", "bucket"), [(1, "1-2"), (2, "1-2"), (3, "3"), (4, "4-5"), (5, "4-5")]
)
def test_rating_bucket(rating, bucket):
    assert rating_bucket(rating) == bucket


def test_sample_is_balanced_across_rating_buckets():
    sample = stratified_sample(make_reviews(), per_bucket=100)

    assert len(sample) == 300
    assert Counter(rating_bucket(r.rating) for r in sample) == {"1-2": 100, "3": 100, "4-5": 100}


def test_at_most_three_reviews_per_movie():
    sample = stratified_sample(make_reviews(n_movies=150, per_movie=10), per_bucket=100)

    assert max(Counter(r.movie_id for r in sample).values()) <= 3


def test_sample_is_reproducible_and_independent_of_input_order():
    reviews = make_reviews()
    shuffled = reviews[:]
    random.Random(99).shuffle(shuffled)

    first = stratified_sample(reviews, per_bucket=100, random_state=42)
    second = stratified_sample(shuffled, per_bucket=100, random_state=42)
    other_seed = stratified_sample(reviews, per_bucket=100, random_state=7)

    assert [r.id for r in first] == [r.id for r in second]
    assert {r.id for r in first} != {r.id for r in other_seed}


def test_not_enough_reviews_in_a_bucket_raises():
    reviews = [Review(i, i, 5, "harika") for i in range(1, 400)]

    with pytest.raises(ValueError, match="1-2"):
        stratified_sample(reviews, per_bucket=100)


@pytest.fixture
def outputs(tmp_path):
    reviews = make_reviews()
    sample = stratified_sample(reviews, per_bucket=100)
    write_outputs(sample, tmp_path, random_state=42)
    return tmp_path, sample


def test_heldout_movies_are_exactly_the_sampled_movies(outputs):
    data_dir, sample = outputs

    heldout = json.loads((data_dir / "heldout_movies.json").read_text(encoding="utf-8"))

    assert heldout["movie_ids"] == sorted({r.movie_id for r in sample})
    assert heldout["random_state"] == 42
    assert heldout["n_reviews"] == 300
    assert heldout["n_reviews_b"] == 100


def test_subset_is_balanced_across_rating_buckets():
    sample = stratified_sample(make_reviews(), per_bucket=100)

    subset = stratified_subset(sample, size=100)

    assert len(subset) == 100
    assert {r.id for r in subset} <= {r.id for r in sample}
    assert Counter(rating_bucket(r.rating) for r in subset) == {"1-2": 34, "3": 33, "4-5": 33}


def test_subset_is_reproducible_and_independent_of_input_order():
    sample = stratified_sample(make_reviews(), per_bucket=100)
    reversed_sample = list(reversed(sample))

    first = stratified_subset(sample, size=100, random_state=42)
    second = stratified_subset(reversed_sample, size=100, random_state=42)
    other_seed = stratified_subset(sample, size=100, random_state=7)

    assert [r.id for r in first] == [r.id for r in second]
    assert {r.id for r in first} != {r.id for r in other_seed}


def test_subset_larger_than_bucket_raises():
    sample = stratified_sample(make_reviews(), per_bucket=10)

    with pytest.raises(ValueError):
        stratified_subset(sample, size=100)


def test_annotation_a_has_all_reviews_b_has_balanced_subset_in_other_order(outputs):
    data_dir, sample = outputs

    a = read_annotation_workbook(data_dir / "annotation_A.xlsx")
    b = read_annotation_workbook(data_dir / "annotation_B.xlsx")

    assert sorted(r.id for r in a) == sorted(r.id for r in sample)
    b_ids = [r.id for r in b]
    assert len(b_ids) == 100
    assert set(b_ids) <= {r.id for r in a}
    ratings = {r.id: r.rating for r in sample}
    assert Counter(rating_bucket(ratings[i]) for i in b_ids) == {"1-2": 34, "3": 33, "4-5": 33}
    assert [r.id for r in a if r.id in set(b_ids)] != b_ids
    texts = {r.id: r.text for r in sample}
    assert all(row.review_text == texts[row.id] for row in a + b)
    assert all(row.label is None and row.note is None for row in a + b)


def test_annotation_file_hides_rating_and_has_label_dropdown(outputs):
    data_dir, sample = outputs

    workbook = load_workbook(data_dir / "annotation_A.xlsx")
    sheet = workbook[LABEL_SHEET]

    assert workbook.sheetnames[0] == "Yönerge"
    guide = " ".join(str(c.value) for c in workbook["Yönerge"]["A"] if c.value)
    assert "Puanı tahmin etmeye çalışma" in guide
    assert "neutral" in guide
    assert [c.value for c in sheet[1]] == ["id", "review_text", "label", "not"]
    assert sheet["B2"].alignment.wrap_text
    assert sheet.column_dimensions["B"].width >= 80
    [validation] = sheet.data_validations.dataValidation
    assert validation.type == "list"
    assert validation.formula1 == '"' + ",".join(LABELS) + '"'
    assert str(validation.sqref) == f"C2:C{len(sample) + 1}"


def test_key_file_keeps_rating_out_of_annotation_files(outputs):
    data_dir, sample = outputs

    key = (data_dir / "sample_300_key.csv").read_text(encoding="utf-8").splitlines()

    assert key[0] == "id,movie_id,rating,rating_bucket,in_B"
    assert len(key) == 301
    assert sum(line.endswith(",1") for line in key[1:]) == 100


def test_main_refuses_to_overwrite_existing_annotations(tmp_path, monkeypatch):
    (tmp_path / "annotation_A.xlsx").write_bytes(b"dolu")
    monkeypatch.setattr("sample_for_annotation.load_reviews", lambda url: make_reviews())

    assert main(["--data-dir", str(tmp_path), "--database-url", "x"]) == 1
    assert (tmp_path / "annotation_A.xlsx").read_bytes() == b"dolu"


def test_main_writes_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr("sample_for_annotation.load_reviews", lambda url: make_reviews())

    assert main(["--data-dir", str(tmp_path), "--database-url", "x"]) == 0
    assert (tmp_path / "annotation_A.xlsx").exists()
    assert (tmp_path / "annotation_B.xlsx").exists()
    assert (tmp_path / "heldout_movies.json").exists()


def test_formula_like_and_control_characters_are_stored_as_plain_text(tmp_path):
    path = tmp_path / "x.xlsx"
    write_annotation_workbook(
        path, [AnnotationRow(1, "=HYPERLINK(1)"), AnnotationRow(2, "zil\x07 sesi")]
    )

    rows = {r.id: r.review_text for r in read_annotation_workbook(path)}

    assert rows == {1: "=HYPERLINK(1)", 2: "zil sesi"}
