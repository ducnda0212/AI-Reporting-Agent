"""Any CSV/TSV/XLSX table -> headers + records. Reuses the Jira reader's decoding but none of its Jira rules
(no required Summary/Issue key, no header renaming), so it works for any source file or report template."""
import os
import re

from server.app.modules.mapping.csv_cleaner import InvalidSchemaError, _unique_headers, csv_rows
from server.app.modules.mapping.tabular_reader import CSV_EXT, XLSX_EXT, UnsupportedFormatError, _result, _xlsx_rows


def guess_header_row(rows: list[list[str]]) -> int | None:
    """Earliest row among the first 10 whose filled-cell count is at least 60% of the widest one, so
    title lines above the real header ("Báo cáo tuần ...") are skipped."""
    counts = [sum(1 for c in r if c.strip()) for r in rows[:10]]
    if not counts or max(counts) == 0:
        return None
    return next(i for i, n in enumerate(counts) if n and n >= 0.6 * max(counts))


def _table(rows, header_row: int | None = None):
    rows = [list(r) for r in rows]
    if header_row is None:
        header_row = guess_header_row(rows)
    if header_row is None or header_row >= len(rows) or not any(c.strip() for c in rows[header_row]):
        raise InvalidSchemaError("E_FILE_INVALID_SCHEMA: empty file")
    raw = [re.sub(r"\s+", " ", h.replace("﻿", "")).strip() for h in rows[header_row]]
    while raw and not raw[-1]:  # trailing empty header cells (stray delimiters)
        raw.pop()
    raw = [h or f"Cột {i + 1}" for i, h in enumerate(raw)]
    headers = _unique_headers(raw)
    records, skipped = [], 0
    for cells in rows[header_row + 1:]:
        if not cells:
            continue
        if not any(c.strip() for c in cells):
            skipped += 1
            continue
        cells = [c.replace("\r\n", "\n").replace("\r", "\n") for c in cells + [""] * (len(raw) - len(cells))]
        records.append(dict(zip(headers, cells)))
    return raw, headers, records, skipped


def _sheet_names(file_bytes: bytes) -> list[str]:
    import io
    import zipfile

    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True)
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        raise InvalidSchemaError("E_FILE_INVALID_SCHEMA: không đọc được file Excel") from e
    try:
        return [ws.title for ws in wb.worksheets]
    finally:
        wb.close()


def list_sheets(file_bytes: bytes, filename: str) -> list[dict]:
    """Every sheet of an .xlsx with its width (filled cells in the widest of the first 10 rows) and row count; `best` marks the sheet
    most likely to hold the table (widest header, then most rows), so a notes/legend sheet in front of the real data is not picked.
    CSV/TSV have a single table."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in XLSX_EXT:
        return [{"index": 0, "name": "Dữ liệu", "cols": 0, "rows": 0, "best": True}]
    out = []
    for i, name in enumerate(_sheet_names(file_bytes)):
        rows = _xlsx_rows(file_bytes, i)
        width = max((sum(1 for c in r if c.strip()) for r in rows[:10]), default=0)
        out.append({"index": i, "name": name, "cols": width, "rows": sum(1 for r in rows if any(c.strip() for c in r))})
    best = max(out, key=lambda s: (s["cols"], s["rows"], -s["index"]), default=None)
    for s in out:
        s["best"] = s is best
    return out


def read_generic(file_bytes: bytes, filename: str, sheet_index: int = -1, header_row: int | None = None):
    """Returns the same TabularResult shape as read_tabular. sheet_index < 0 = pick the most table-like sheet of an .xlsx."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in XLSX_EXT:
        n = len(_sheet_names(file_bytes))
        if sheet_index < 0 or sheet_index >= n:  # chưa chọn hoặc chỉ số lạ: tự lấy sheet giống bảng nhất, không báo lỗi
            sheet_index = next((s["index"] for s in list_sheets(file_bytes, filename) if s["best"]), 0)
        return _result(*_table(_xlsx_rows(file_bytes, sheet_index), header_row))
    if ext in CSV_EXT:
        return _result(*_table(csv_rows(file_bytes), header_row))
    raise UnsupportedFormatError("E_FILE_UNSUPPORTED_FORMAT: chỉ hỗ trợ .csv, .tsv, .xlsx, .xlsm")
