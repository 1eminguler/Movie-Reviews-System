"""İki etiketleyicinin uyumunu ölçer ve nihai (gold) etiketleri üretir.

Kullanım (ml/ klasöründe): python -m agreement [--a data/annotation_A.xlsx]
    [--b data/annotation_B.xlsx] [--out-dir data]

A örneklemin tamamını (300), B onun tabakalı bir alt kümesini (100) etiketler. B'deki her
yorum A'da olmalıdır; A'daki diğer yorumların B karşılığı olmaması hata değildir.

Çıktılar:
- Ekrana: YALNIZCA ortak yorumlar üzerinden uyum yüzdesi, Cohen's kappa, karışıklık matrisi
  (satır = A, sütun = B).
- data/disagreements.xlsx: ortak yorumlardaki anlaşmazlıklar; hakem 'final_label' sütununu
  doldurur. Dosya yeniden üretilirken önceden girilmiş final_label değerleri korunur.
- data/gold_300.csv: A'nın tüm yorumları; id, label, source, review_text. source:
  single (yalnız A etiketledi) | agreed (A = B) | adjudicated (hakem kararı) |
  unresolved (A ≠ B ve karar yok; label boş).
"""

import argparse
import csv
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from annotation_io import (
    DATA_DIR,
    LABELS,
    AnnotationRow,
    normalize_label,
    read_annotation_workbook,
    set_text,
)

DISAGREEMENT_SHEET = "Anlaşmazlıklar"
DISAGREEMENT_COLUMNS = ("id", "review_text", "label_A", "label_B", "not_A", "not_B", "final_label")


def percent_agreement(a: Sequence[str], b: Sequence[str]) -> float:
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a)


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float:
    n = len(a)
    observed = percent_agreement(a, b)
    count_a, count_b = Counter(a), Counter(b)
    expected = sum(count_a[label] * count_b[label] for label in count_a) / (n * n)
    if expected == 1:
        # İki etiketleyici de her öğeye aynı tek etiketi vermiş: tam uyum.
        return 1.0
    return (observed - expected) / (1 - expected)


def confusion_matrix(
    a: Sequence[str], b: Sequence[str], labels: Sequence[str] = LABELS
) -> dict[str, dict[str, int]]:
    matrix = {row: dict.fromkeys(labels, 0) for row in labels}
    for x, y in zip(a, b, strict=True):
        matrix[x][y] += 1
    return matrix


def format_matrix(matrix: dict[str, dict[str, int]]) -> str:
    labels = list(matrix)
    width = max(len(label) for label in labels) + 2
    lines = ["A \\ B".ljust(width) + "".join(label.rjust(width) for label in labels)]
    for row in labels:
        lines.append(row.ljust(width) + "".join(str(matrix[row][c]).rjust(width) for c in labels))
    return "\n".join(lines)


def validate(rows: list[AnnotationRow], name: str) -> list[str]:
    problems = []
    missing = [r.id for r in rows if r.label is None]
    invalid = [f"{r.id}={r.label!r}" for r in rows if r.label is not None and r.label not in LABELS]
    duplicates = [i for i, c in Counter(r.id for r in rows).items() if c > 1]
    if missing:
        problems.append(f"{name}: {len(missing)} yorum etiketsiz (ör. id {missing[:5]})")
    if invalid:
        problems.append(f"{name}: geçersiz etiket {invalid[:5]}")
    if duplicates:
        problems.append(f"{name}: tekrarlanan id {duplicates[:5]}")
    return problems


def read_final_labels(path: Path) -> dict[int, str]:
    if not path.exists():
        return {}
    sheet = load_workbook(path, read_only=True)[DISAGREEMENT_SHEET]
    finals = {}
    for values in sheet.iter_rows(min_row=2, values_only=True):
        label = normalize_label(values[6])
        if values[0] is not None and label is not None:
            if label not in LABELS:
                raise ValueError(f"{path.name}: id {values[0]} için geçersiz final_label {label!r}")
            finals[int(values[0])] = label
    return finals


def write_disagreements(
    path: Path,
    ids: list[int],
    a: dict[int, AnnotationRow],
    b: dict[int, AnnotationRow],
    finals: dict[int, str],
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = DISAGREEMENT_SHEET
    sheet.append(list(DISAGREEMENT_COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDDDDD")
    for review_id in ids:
        sheet.append(
            [
                review_id,
                None,
                a[review_id].label,
                b[review_id].label,
                None,
                None,
                finals.get(review_id),
            ]
        )
        row = sheet.max_row
        set_text(sheet.cell(row, 2), a[review_id].review_text)
        set_text(sheet.cell(row, 5), a[review_id].note)
        set_text(sheet.cell(row, 6), b[review_id].note)
    for letter, width in zip("ABCDEFG", (10, 100, 12, 12, 30, 30, 14), strict=True):
        sheet.column_dimensions[letter].width = width
    for cells in sheet.iter_rows(min_row=2):
        for cell in cells:
            cell.alignment = Alignment(vertical="top", wrap_text=cell.column_letter in "BEF")
    sheet.freeze_panes = "A2"
    validation = DataValidation(type="list", formula1=f'"{",".join(LABELS)}"', allow_blank=True)
    sheet.add_data_validation(validation)
    validation.add(f"G2:G{max(len(ids) + 1, 2)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def write_gold(
    path: Path,
    ids: list[int],
    a: dict[int, AnnotationRow],
    b: dict[int, AnnotationRow],
    finals: dict[int, str],
) -> Counter[str]:
    """`ids` = A'nın tüm yorumları; etiket A'dan, ortaklardaki anlaşmazlıkta hakemden."""
    sources: Counter[str] = Counter()
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id", "label", "source", "review_text"])
        for review_id in ids:
            label_a = a[review_id].label
            if review_id not in b:
                label, source = label_a, "single"
            elif label_a == b[review_id].label:
                label, source = label_a, "agreed"
            elif review_id in finals:
                label, source = finals[review_id], "adjudicated"
            else:
                label, source = "", "unresolved"
            sources[source] += 1
            writer.writerow([review_id, label, source, a[review_id].review_text])
    return sources


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agreement")
    parser.add_argument("--a", type=Path, default=DATA_DIR / "annotation_A.xlsx")
    parser.add_argument("--b", type=Path, default=DATA_DIR / "annotation_B.xlsx")
    parser.add_argument("--out-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)

    rows_a, rows_b = read_annotation_workbook(args.a), read_annotation_workbook(args.b)
    problems = validate(rows_a, "A") + validate(rows_b, "B")
    by_a, by_b = {r.id: r for r in rows_a}, {r.id: r for r in rows_b}
    only_b = sorted(set(by_b) - set(by_a))
    if only_b:
        problems.append(f"B'de olup A'da olmayan yorum: {len(only_b)} (ör. id {only_b[:5]})")
    if problems:
        print("Hata:\n  " + "\n  ".join(problems))
        return 1

    ids = sorted(by_a)
    common = sorted(by_b)
    labels_a = [by_a[i].label for i in common]
    labels_b = [by_b[i].label for i in common]
    disagreement_ids = [i for i in common if by_a[i].label != by_b[i].label]

    disagreements_path = args.out_dir / "disagreements.xlsx"
    finals = {
        i: label
        for i, label in read_final_labels(disagreements_path).items()
        if i in disagreement_ids
    }
    write_disagreements(disagreements_path, disagreement_ids, by_a, by_b, finals)
    sources = write_gold(args.out_dir / "gold_300.csv", ids, by_a, by_b, finals)

    print(f"Ortak yorum: {len(common)} (A: {len(ids)}, B: {len(common)})")
    print("Metrikler yalnızca ortak yorumlar üzerinden:")
    print(f"Uyum yüzdesi: {percent_agreement(labels_a, labels_b):.1%}")
    print(f"Cohen's kappa: {cohen_kappa(labels_a, labels_b):.3f}")
    print("Dağılım A (ortak): " + ", ".join(f"{k}: {Counter(labels_a)[k]}" for k in LABELS))
    print("Dağılım B (ortak): " + ", ".join(f"{k}: {Counter(labels_b)[k]}" for k in LABELS))
    all_a = Counter(by_a[i].label for i in ids)
    print(f"Dağılım A (tümü, {len(ids)}): " + ", ".join(f"{k}: {all_a[k]}" for k in LABELS))
    print("Karışıklık matrisi (satır = A, sütun = B):")
    print(format_matrix(confusion_matrix(labels_a, labels_b)))
    print(
        f"Anlaşmazlık: {len(disagreement_ids)} -> {disagreements_path.resolve()}\n"
        f"Gold: single {sources['single']}, agreed {sources['agreed']}, "
        f"adjudicated {sources['adjudicated']}, "
        f"unresolved {sources['unresolved']} -> {(args.out_dir / 'gold_300.csv').resolve()}"
    )
    if sources["unresolved"]:
        print(
            "Uyarı: çözülmemiş anlaşmazlıklar var; disagreements.xlsx'te final_label'ı doldurup "
            "tekrar çalıştır (girilen değerler korunur)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
