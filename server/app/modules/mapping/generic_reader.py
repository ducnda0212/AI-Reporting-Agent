"""Any CSV/TSV/XLSX table -> headers + records. Reuses the Jira reader's decoding but none of its Jira rules
(no required Summary/Issue key, no header renaming), so it works for any source file or report template."""
import os
import re
from collections import Counter
from dataclasses import dataclass, field

from server.app.modules.mapping.csv_cleaner import InvalidSchemaError, _unique_headers, csv_rows
from server.app.modules.mapping.tabular_reader import CSV_EXT, XLSX_EXT, UnsupportedFormatError, _result, _xlsx_rows


def guess_header_row(rows: list[list[str]]) -> int | None:
    """Earliest row among the first 10 whose filled-cell count is at least 60% of the widest one, so
    title lines above the real header ("Báo cáo tuần ...") are skipped."""
    counts = [sum(1 for c in r if c.strip()) for r in rows[:10]]
    if not counts or max(counts) == 0:
        return None
    return next(i for i, n in enumerate(counts) if n and n >= 0.6 * max(counts))


@dataclass
class TableMeta:
    """What the reader had to do to turn the sheet into a table (playbook B0): where the header was, what sat above it, what it skipped."""
    header_row: int = 0                                      # 0-based row index of the header in the sheet
    title_lines: list[str] = field(default_factory=list)     # non-empty text found above the header (report titles)
    raw_headers: list[str] = field(default_factory=list)     # header texts, "" for a header cell left blank
    duplicate_names: dict[str, int] = field(default_factory=dict)  # header text -> how many columns carry it (>1)
    unnamed_cols: int = 0
    blank_rows: int = 0                                      # fully blank rows skipped
    sparse_rows: int = 0                                     # rows with only 1-2 filled cells in a wide table (banners, section labels)
    n_cols: int = 0
    form: dict = field(default_factory=dict)                 # phiếu dọc đã xoay: {"records", "sheets", "fields", "title"}; rỗng = bảng ngang bình thường


def _table(rows, header_row: int | None = None):
    rows = [list(r) for r in rows]
    if header_row is None:
        header_row = guess_header_row(rows)
    if header_row is None or header_row >= len(rows) or not any(c.strip() for c in rows[header_row]):
        raise InvalidSchemaError("E_FILE_INVALID_SCHEMA: empty file")
    raw = [re.sub(r"\s+", " ", h.replace("﻿", "")).strip() for h in rows[header_row]]
    while raw and not raw[-1]:  # trailing empty header cells (stray delimiters)
        raw.pop()
    blank_headers = [h for h in raw if not h]
    meta = TableMeta(header_row=header_row, raw_headers=list(raw), unnamed_cols=len(blank_headers), n_cols=len(raw))
    meta.title_lines = [" ".join(c.strip() for c in r if c.strip())[:120] for r in rows[:header_row] if any(c.strip() for c in r)][:3]
    meta.duplicate_names = {h: n for h, n in Counter(h for h in raw if h).items() if n > 1}
    raw = [h or f"Cột {i + 1}" for i, h in enumerate(raw)]
    headers = _unique_headers(raw)
    records, skipped = [], 0
    for cells in rows[header_row + 1:]:
        if not cells:
            continue
        if not any(c.strip() for c in cells):
            skipped += 1
            continue
        if len(raw) >= 5 and sum(1 for c in cells if c.strip()) <= 2:
            meta.sparse_rows += 1
        cells = [c.replace("\r\n", "\n").replace("\r", "\n") for c in cells + [""] * (len(raw) - len(cells))]
        records.append(dict(zip(headers, cells)))
    meta.blank_rows = skipped
    return raw, headers, records, skipped, meta


_KEY_HEAD = re.compile(r"(trường|thông tin|khóa|khoá|key|field|thuộc tính|hạng mục|tiêu chí|chỉ tiêu|nội dung|giá trị|value|mục)", re.I)
_DATE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9_.\-/]{2,}$")
_NUM = re.compile(r"^-?[\d.,]+%?$")


def _kind(v: str) -> str:
    v = v.strip()
    if _DATE.match(v):
        return "date"
    if "http://" in v or "https://" in v:
        return "url"
    if _EMAIL.search(v):
        return "email"
    if _NUM.match(v):
        return "num"
    if _CODE.match(v):
        return "code"
    return "long" if len(v) > 40 or ";" in v or "\n" in v else "text"


def vertical_form(rows: list[list[str]]) -> dict | None:
    """Phiếu dọc "khóa – giá trị" (cột trái là tên trường, các cột bên phải là nội dung của 1 hoặc vài phiếu) -> {"labels", "records",
    "title"}; None nếu là bảng ngang bình thường. Dấu hiệu, phải có đủ: nội dung chỉ nằm trong 2–6 cột đầu, ≥ 4 trường, tên trường
    ngắn, không trùng, không phải số/mã/ngày; và giá trị của một phiếu thuộc ≥ 3 loại khác nhau (ngày, email, mã, chữ dài…), điều mà
    một cột của bảng ngang không có."""
    rows = [[c.strip() for c in r] for r in rows]
    rows = [r[:max((i + 1 for i, c in enumerate(r) if c), default=0)] for r in rows]
    filled = [r for r in rows if any(r)]
    title = []
    while filled and sum(1 for c in filled[0] if c) <= 1 and (len(filled) < 2 or sum(1 for c in filled[1] if c) >= 2):
        title.append(next(c for c in filled[0] if c))  # dòng tiêu đề gộp ô phía trên phiếu
        filled = filled[1:]
        if len(title) >= 3:
            break
    if len(filled) < 4:
        return None
    width = max(len(r) for r in filled)
    if not 2 <= width <= 6:
        return None
    head = None
    if _KEY_HEAD.search(filled[0][0] or "") and all(not _DATE.match(c) and not _EMAIL.search(c) for c in filled[0][1:]):
        head, filled = filled[0], filled[1:]
    labels: list[str] = []
    vals: list[list[str]] = []
    for r in filled:
        r = r + [""] * (width - len(r))
        if not r[0]:
            if labels:  # dòng không có tên trường: phần tiếp theo của trường phía trên
                vals[-1] = [(a + "\n" + b).strip() if b else a for a, b in zip(vals[-1], r[1:])]
            continue
        labels.append(re.sub(r"\s+", " ", r[0]).rstrip(":："))
        vals.append(r[1:])
    if len(labels) < 4 or len(labels) > 80:
        return None
    folded = [lb.casefold() for lb in labels]
    if len(set(folded)) != len(folded):
        return None
    bad = sum(1 for lb in labels if len(lb) > 50 or len(lb.split()) > 8 or _kind(lb) in ("date", "email", "url", "num")
              or (_kind(lb) == "code" and any(ch.isdigit() for ch in lb)))  # "PIC", "KPI" là tên trường; "P-12" là dữ liệu
    if bad > len(labels) * 0.1:
        return None
    records = []
    for j in range(width - 1):
        col = [v[j] for v in vals]
        if sum(1 for c in col if c) < max(2, len(labels) // 3):
            continue
        records.append(col)
    if not records or len({_kind(c) for c in records[0] if c}) < 3:
        return None
    return {"labels": labels, "records": records, "title": title[0] if title else "", "head": head}


def _merge_forms(forms: list[dict]) -> tuple[list[str], list[list[str]]]:
    labels: list[str] = []
    for f in forms:
        labels += [lb for lb in f["labels"] if lb.casefold() not in {x.casefold() for x in labels}]
    pos = {lb.casefold(): i for i, lb in enumerate(labels)}
    out = []
    for f in forms:
        for rec in f["records"]:
            row = [""] * len(labels)
            for lb, v in zip(f["labels"], rec):
                row[pos[lb.casefold()]] = v
            out.append(row)
    return labels, out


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


def _rows_of(file_bytes: bytes, filename: str, sheet_index: int):
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in XLSX_EXT:
        n = len(_sheet_names(file_bytes))
        if sheet_index < 0 or sheet_index >= n:  # chưa chọn hoặc chỉ số lạ: tự lấy sheet giống bảng nhất, không báo lỗi
            sheet_index = next((s["index"] for s in list_sheets(file_bytes, filename) if s["best"]), 0)
        return _xlsx_rows(file_bytes, sheet_index)
    if ext in CSV_EXT:
        return csv_rows(file_bytes)
    raise UnsupportedFormatError("E_FILE_UNSUPPORTED_FORMAT: chỉ hỗ trợ .csv, .tsv, .xlsx, .xlsm")


def read_generic_meta(file_bytes: bytes, filename: str, sheet_index: int = -1, header_row: int | None = None, pivot: bool = True):
    """(TabularResult, TableMeta). sheet_index < 0 = pick the most table-like sheet of an .xlsx.
    pivot: phiếu dọc khóa – giá trị được xoay thành bảng ngang (mỗi phiếu 1 dòng, mỗi trường 1 cột); các sheet khác cũng là phiếu dọc
    cùng bộ trường (≥ 60% trường trùng) được gộp thêm, mỗi sheet thành dòng riêng. Mẫu báo cáo không xoay (pivot=False)."""
    rows = [list(r) for r in _rows_of(file_bytes, filename, sheet_index)]
    form = vertical_form(rows) if pivot and header_row is None else None
    if form is None:
        *parts, meta = _table(rows, header_row)
        return _result(*parts), meta
    forms, sheets = [form], 1
    if os.path.splitext(filename or "")[1].lower() in XLSX_EXT:
        names = _sheet_names(file_bytes)
        mine = {lb.casefold() for lb in form["labels"]}
        for i in range(len(names)):
            other = vertical_form(_xlsx_rows(file_bytes, i))
            if other is None or other["labels"] == form["labels"] and other["records"] == form["records"]:
                continue
            theirs = {lb.casefold() for lb in other["labels"]}
            if len(mine & theirs) >= 0.6 * len(mine | theirs):
                forms.append(other)
                sheets += 1
    labels, recs = _merge_forms(forms)
    *parts, meta = _table([labels] + recs, 0)
    meta.form = {"records": len(recs), "sheets": sheets, "fields": len(labels), "title": form["title"],
                 "key_header": " | ".join(c for c in (form["head"] or []) if c)}
    return _result(*parts), meta


def read_generic(file_bytes: bytes, filename: str, sheet_index: int = -1, header_row: int | None = None, pivot: bool = True):
    """Returns the same TabularResult shape as read_tabular."""
    return read_generic_meta(file_bytes, filename, sheet_index, header_row, pivot)[0]
