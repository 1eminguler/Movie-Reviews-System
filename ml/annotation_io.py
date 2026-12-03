"""Etiketleme Excel dosyalarının ortak biçimi (yazma ve okuma)."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR / "data"

# backend/app/core/enums.py SentimentLabel ile aynı küme ve sıra.
LABELS = ("positive", "neutral", "negative")

GUIDE_SHEET = "Yönerge"
LABEL_SHEET = "Etiketleme"
COLUMNS = ("id", "review_text", "label", "not")

GUIDELINES = (
    "Film yorumu duygu etiketleme yönergesi",
    "",
    "Görev: 'Etiketleme' sayfasındaki her yorum için 'label' sütunundan bir etiket seç.",
    "Etiket = yazarın filme karşı GENEL tutumu: positive / neutral / negative.",
    "Puanı tahmin etmeye çalışma; yalnızca metne bak.",
    "Karışık ama dengeliyse (artılar ve eksiler aşağı yukarı eşit) neutral.",
    "Belirgin biçimde ağır basan bir taraf varsa o tarafı seç.",
    "Emin değilsen yine bir etiket seç ve nedenini 'not' sütununa kısaca yaz.",
    "Diğer etiketleyiciyle konuşmadan, bağımsız etiketle.",
    "'id' ve 'review_text' sütunlarını değiştirme; satır sırası önemli değil.",
)


@dataclass(frozen=True)
class AnnotationRow:
    id: int
    review_text: str
    label: str | None = None
    note: str | None = None


def set_text(cell: Cell, value: str | None) -> None:
    """Metni düz metin olarak yazar: '=' ile başlasa da formül sayılmaz; Excel'in kabul
    etmediği kontrol karakterleri çıkarılır (yalnızca görüntü; DB metni değişmez)."""
    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value) if value is not None else None
    if value is not None:
        cell.data_type = "s"


def write_annotation_workbook(path: Path, rows: Iterable[AnnotationRow]) -> None:
    rows = list(rows)
    workbook = Workbook()

    guide = workbook.active
    guide.title = GUIDE_SHEET
    guide.column_dimensions["A"].width = 110
    for line in GUIDELINES:
        guide.append([line])
    guide["A1"].font = Font(bold=True, size=14)

    sheet = workbook.create_sheet(LABEL_SHEET)
    sheet.append(list(COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDDDDD")
    for row in rows:
        sheet.append([row.id, None, row.label, row.note])
        set_text(sheet.cell(sheet.max_row, 2), row.review_text)

    for letter, width in zip("ABCD", (10, 110, 14, 40), strict=True):
        sheet.column_dimensions[letter].width = width
    top = Alignment(vertical="top")
    wrapped = Alignment(vertical="top", wrap_text=True)
    for cells in sheet.iter_rows(min_row=2):
        cells[0].alignment = top
        cells[1].alignment = wrapped
        cells[2].alignment = top
        cells[3].alignment = wrapped
    sheet.freeze_panes = "A2"

    validation = DataValidation(
        type="list",
        formula1=f'"{",".join(LABELS)}"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Geçersiz etiket",
        error=f"Yalnızca şunlardan biri: {', '.join(LABELS)}",
    )
    sheet.add_data_validation(validation)
    validation.add(f"C2:C{max(len(rows) + 1, 2)}")

    workbook.active = 1
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def normalize_label(value: object) -> str | None:
    if value is None:
        return None
    label = str(value).strip().lower()
    return label or None


def read_annotation_workbook(path: Path) -> list[AnnotationRow]:
    """Etiketleme sayfasını okur; etiketi küçük harfe çevirir, boş hücreyi None yapar."""
    sheet = load_workbook(path, read_only=True)[LABEL_SHEET]
    rows = sheet.iter_rows(values_only=True)
    header = tuple(str(value).strip() if value is not None else "" for value in next(rows))
    if header[: len(COLUMNS)] != COLUMNS:
        raise ValueError(f"{path.name}: beklenen sütunlar {COLUMNS}, bulunan {header}")
    result = []
    for values in rows:
        if values[0] is None:
            continue
        note = values[3]
        result.append(
            AnnotationRow(
                id=int(values[0]),
                review_text=str(values[1]),
                label=normalize_label(values[2]),
                note=str(note).strip() if note not in (None, "") else None,
            )
        )
    return result
