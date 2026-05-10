import csv
import json
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".pdf", ".docx", ".xlsx", ".pptx"}


@dataclass
class TextUnit:
    text: str
    page: str | None = None
    section: str | None = None


def extract_text_units(path: Path) -> list[TextUnit]:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件类型：{suffix}")
    if suffix in {".txt", ".md", ".markdown"}:
        return _extract_plain(path)
    if suffix == ".csv":
        return _extract_csv(path)
    if suffix == ".json":
        return _extract_json(path)
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix == ".xlsx":
        return _extract_xlsx(path)
    if suffix == ".pptx":
        return _extract_pptx(path)
    raise ValueError(f"不支持的文件类型：{suffix}")


def _extract_plain(path: Path) -> list[TextUnit]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return [TextUnit(text=text)]


def _extract_csv(path: Path) -> list[TextUnit]:
    rows: list[str] = []
    with path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as file:
        for row in csv.reader(file):
            if any(cell.strip() for cell in row):
                rows.append(" | ".join(cell.strip() for cell in row))
    return [TextUnit(text="\n".join(rows), section="CSV")]


def _extract_json(path: Path) -> list[TextUnit]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    try:
        data = json.loads(raw)
        text = json.dumps(data, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        text = raw
    return [TextUnit(text=text, section="JSON")]


def _extract_pdf(path: Path) -> list[TextUnit]:
    reader = PdfReader(str(path))
    units: list[TextUnit] = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            units.append(TextUnit(text=text, page=str(index)))
    return units


def _extract_docx(path: Path) -> list[TextUnit]:
    doc = DocxDocument(str(path))
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        value = paragraph.text.strip()
        if value:
            parts.append(value)
    for table_index, table in enumerate(doc.tables, start=1):
        parts.append(f"表格 {table_index}")
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return [TextUnit(text="\n".join(parts))]


def _extract_xlsx(path: Path) -> list[TextUnit]:
    workbook = load_workbook(str(path), read_only=True, data_only=True)
    units: list[TextUnit] = []
    for sheet in workbook.worksheets:
        rows: list[str] = []
        for row in sheet.iter_rows(values_only=True):
            values = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
            if values:
                rows.append(" | ".join(values))
        if rows:
            units.append(TextUnit(text="\n".join(rows), section=sheet.title))
    workbook.close()
    return units


def _extract_pptx(path: Path) -> list[TextUnit]:
    presentation = Presentation(str(path))
    units: list[TextUnit] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                parts.append(shape.text.strip())
        if parts:
            units.append(TextUnit(text="\n".join(parts), page=str(slide_index), section="Slide"))
    return units
