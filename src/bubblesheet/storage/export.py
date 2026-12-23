"""CSV, JSON and XLSX export of final values (docs/DESIGN.md section 9).

- IDs stay text everywhere: `06613186` keeps its zero (rule 2). XLSX cells are written as text with
  the text number format, because Excel drops leading zeros from numbers.
- Formula protection: a text cell starting with =, +, - or @ never runs as a formula. CSV puts an
  apostrophe in front; XLSX stores it as a plain string.
- CSV is UTF-8 with a BOM, so Excel shows names correctly. Reasons are joined with "; ".
- Every sheet is exported with its status column, so unreviewed rows are visible.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path

from bubblesheet.models import SheetRecord

FORMULA_START = ("=", "+", "-", "@")


def columns(field_names: Sequence[str]) -> list[str]:
    return ["sheet_id", "filename", "page", *field_names, "status", "review_reasons"]


def row(record: SheetRecord, field_names: Sequence[str]) -> list[str]:
    values = []
    for name in field_names:
        result = record.fields.get(name)
        values.append("" if result is None or result.value is None else result.value)
    return [
        record.sheet_id,
        record.source.filename,
        str(record.source.page_number),
        *values,
        record.status.value,
        "; ".join(record.review_reasons),
    ]


def protect(cell: str) -> str:
    """A cell that a spreadsheet would run as a formula gets an apostrophe in front."""
    return "'" + cell if cell.startswith(FORMULA_START) else cell


def to_csv(records: Sequence[SheetRecord], field_names: Sequence[str], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns(field_names))
        for record in records:
            writer.writerow([protect(c) for c in row(record, field_names)])


def to_json(records: Sequence[SheetRecord], path: Path) -> None:
    payload = [json.loads(r.model_dump_json()) for r in records]
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def to_xlsx(records: Sequence[SheetRecord], field_names: Sequence[str], path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "records"
    sheet.append(columns(field_names))
    for record in records:
        sheet.append(row(record, field_names))
    for cells in sheet.iter_rows(min_row=2):
        for cell in cells:
            cell.data_type = "s"  # text, never a number or a formula
            cell.number_format = "@"
    book.save(path)


def export(records: Sequence[SheetRecord], field_names: Sequence[str], fmt: str, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "csv":
        to_csv(records, field_names, path)
    elif fmt == "json":
        to_json(records, path)
    elif fmt == "xlsx":
        to_xlsx(records, field_names, path)
    else:
        raise ValueError(f"Unknown export format {fmt!r}: use csv, json or xlsx.")
    return path
