import json
import math
import re
from copy import copy
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import openpyxl
from openpyxl.styles import PatternFill
from openpyxl.worksheet.cell_range import MultiCellRange
from openpyxl.utils import column_index_from_string, get_column_letter

from server.app.core.config import settings
from server.app.models.version import ReportVersion
from server.app.modules.ingestion.cycles import weeks_for_cycle
from server.app.modules.mapping.catalog import SHEET, TEMPLATE_NAME as DEFAULT_TEMPLATE
from server.app.schemas.row import COLUMN_FIELDS

FIRST_ROW, TEMPLATE_LAST_ROW = 3, 70  # template body rows 3..70 (68 rows) carry the data style
WEEK_FIRST_COL = column_index_from_string("AL")  # AL..AW = 4 blocks x (ht, kh, vd)
WEEK_LABELS = ("AL1", "AO1", "AR1", "AU1")
LONG_COLS = {"C", "D", "E", "K", "M", "N", "AK", *(l for l in COLUMN_FIELDS if column_index_from_string(l) >= WEEK_FIRST_COL)}
DATE_FIELDS = {"start", "end"}
_CYCLE = re.compile(r"(\d{4})_(\d{2})")


def sanitize_export_filename(name: str | None, fallback: str) -> str:
    base = (name or "").replace("\\", "/").split("/")[-1].replace("..", "").strip()
    base = base or fallback
    return base if base.lower().endswith(".xlsx") else base + ".xlsx"


def resolve_template_path(cycle_id: str) -> Path:
    templates = Path(settings.TEMPLATES_DIR)
    m = _CYCLE.match(cycle_id)
    month_template = templates / f"template_{m[1]}_{m[2]}.xlsx" if m else None
    return month_template if month_template and month_template.exists() else templates / DEFAULT_TEMPLATE


def _to_date(text: str) -> date | str:
    try:
        return datetime.strptime(text, "%d/%m/%Y").date()
    except ValueError:
        return text  # shortcut: unparsable text stays text, upgrade if Jira ever sends other date formats


def _safe_excel_value(val):
    """Text a spreadsheet app would run as a formula (=, +, -, @, leading tab/CR) is stored with a ' prefix."""
    if isinstance(val, str) and val and (val[0] in ("\t", "\r") or val.lstrip()[:1] in ("=", "+", "-", "@")):
        return "'" + val
    return val


def _raw_ma(snap_ma: str) -> str:
    """Snapshot row key -> displayed code: a repeated code is keyed "x.x.x#2"."""
    return snap_ma.partition("#")[0]


def _put(ws, row: int, letter: str, fid: str, value, fmt: dict, wrap: dict, key: str) -> None:
    cell = ws[f"{letter}{row}"]
    if fid in DATE_FIELDS and isinstance(value, str) and value:
        value = _to_date(value)
        if isinstance(value, date):
            cell.number_format = "d/m/yyyy"
    cell.value = _safe_excel_value(value)
    f = fmt.get(key) or {}
    if f.get("b") or f.get("i") or f.get("u") or f.get("s") or f.get("color"):
        font = copy(cell.font)
        font.b, font.i = f.get("b") or font.b, f.get("i") or font.i
        font.u = "single" if f.get("u") else font.u
        font.strike = f.get("s") or font.strike
        if f.get("color"):
            font.color = f["color"].lstrip("#")
        cell.font = font
    if f.get("fill"):
        cell.fill = PatternFill("solid", fgColor=f["fill"].lstrip("#"))
    al = copy(cell.alignment)
    al.horizontal, al.vertical = f.get("ha") or al.horizontal, {"middle": "center"}.get(f.get("va"), f.get("va")) or al.vertical
    long = letter in LONG_COLS or (isinstance(value, str) and "\n" in value)
    al.wrap_text = wrap.get(key, True if long else al.wrap_text)
    cell.alignment = al


def _lines(value) -> list[str]:
    return ["0" * 10] if isinstance(value, date) else str(value).split("\n")


def _auto_fit(ws, last_row: int, tpl_widths: dict[str, float], base_height: float) -> None:
    """Fill column widths the template leaves open (from row 2 + data), then row heights from the wrapped line count.
    Template widths and the template row height stay as the floor."""
    widths = {}
    for c in range(1, len(COLUMN_FIELDS) + 1):
        letter = get_column_letter(c)
        if letter in tpl_widths:
            widths[letter] = tpl_widths[letter]
            continue
        head = ws.cell(2, c).value
        need = math.ceil(len(str(head)) / 2) if head else 0  # row 2 is ~2 lines tall
        for r in range(FIRST_ROW, last_row + 1):
            if (v := ws.cell(r, c).value) is not None:
                need = max(need, *(len(line) for line in _lines(v)))
        lo, hi = (16, 52) if letter in LONG_COLS else (10, 26)
        widths[letter] = 5 if COLUMN_FIELDS[letter] == "x" else max(lo, min(hi, need + 2))
        ws.column_dimensions[letter].width = widths[letter]
    for r in range(FIRST_ROW, last_row + 1):
        n = max([sum(max(1, math.ceil(len(line) / max(1, widths[get_column_letter(c)] - 2))) if cell.alignment.wrap_text else 1
                     for line in _lines(v))
                 for c in range(1, len(COLUMN_FIELDS) + 1) if (v := (cell := ws.cell(r, c)).value) is not None], default=1)
        ws.row_dimensions[r].height = max(base_height, min(260.0, n * 15.5 + 8.0))


def build_excel_from_version(
    version: ReportVersion, ex_cols: Literal["vis", "all"] = "vis", hidden: dict[str, bool] | None = None,
    only_current_week: bool = False, append_override_note: bool = True, file_name: str | None = None,
) -> tuple[Path, str]:
    """Write a locked version into the blank report template; returns (saved path, download file name)."""
    snap, raw_notes = json.loads(version.snap_json), json.loads(version.raw_notes_json)
    fmt, wrap = json.loads(version.fmt_json), json.loads(version.wrap_json)
    hidden = json.loads(version.hidden_json) if hidden is None else hidden
    wb = openpyxl.load_workbook(resolve_template_path(version.cycle_id))
    ws = wb[SHEET]
    for name in wb.sheetnames:
        if name != SHEET:
            del wb[name]
    wb.active = 0
    tpl_widths = {get_column_letter(i): d.width for d in ws.column_dimensions.values() if d.width and d.min
                  for i in range(d.min, (d.max or d.min) + 1)}
    base_height = ws.row_dimensions[FIRST_ROW].height or 22.0
    for k, d in ws.column_dimensions.items():  # split grouped <col> ranges so per-letter widths never overlap
        d.min = d.max = column_index_from_string(k)
    for letter, w in tpl_widths.items():
        ws.column_dimensions[letter].width = w
    month = int(version.cycle_id[5:7])
    for cell, w in zip(WEEK_LABELS, weeks_for_cycle(version.cycle_id)):
        ws[cell].value = f"Tuần {w['week']:02d}/{month:02d} (từ {w['start']:%d/%m} - {w['end']:%d/%m/%Y})"

    groups: dict[str, list[str]] = {}  # Grid order: rows of one Mảng việc together, groups by first appearance
    for snap_ma in dict.fromkeys(k.partition("|")[0] for k in snap):
        groups.setdefault(snap.get(f"{snap_ma}|mang") or "", []).append(snap_ma)
    snap_mas = [m for g in groups.values() for m in g]
    n, body = len(snap_mas), TEMPLATE_LAST_ROW - FIRST_ROW + 1
    last = FIRST_ROW + n - 1
    if n < body:
        ws.delete_rows(FIRST_ROW + n, body - n)
        for r in [r for r in ws.row_dimensions if r > last]:
            del ws.row_dimensions[r]
    for r in range(TEMPLATE_LAST_ROW + 1, last + 1):  # rows past the template keep the pattern of its last body row
        for c in range(1, len(COLUMN_FIELDS) + 1):
            ws.cell(r, c)._style = copy(ws.cell(TEMPLATE_LAST_ROW, c)._style)
    for dv in ws.data_validations.dataValidation:  # the I / J dropdowns follow the data rows
        col = get_column_letter(next(iter(dv.sqref.ranges)).min_col)
        dv.sqref = MultiCellRange(f"{col}{FIRST_ROW}:{col}{max(TEMPLATE_LAST_ROW, last)}")

    cur_block = int(version.wk[1]) - 1
    prev_mang = None
    for row, snap_ma in enumerate(snap_mas, FIRST_ROW):
        for letter, fid in COLUMN_FIELDS.items():
            idx, key = column_index_from_string(letter), f"{snap_ma}|{fid}"
            if fid == "x" or (ex_cols == "vis" and hidden.get(fid) and fid != "ma"):  # a hidden column leaks no values
                continue
            if fid == "mang":
                value = snap.get(key) or ""
                value, prev_mang = (None if value == prev_mang else value), value
            elif fid == "ma":
                value = snap.get(key) or _raw_ma(snap_ma)
            elif idx >= WEEK_FIRST_COL:
                if only_current_week and (idx - WEEK_FIRST_COL) // 3 != cur_block:
                    continue
                value = snap.get(key)
            elif fid == "note" and not append_override_note:
                value = raw_notes.get(snap_ma, raw_notes.get(_raw_ma(snap_ma), ""))
            elif key in snap:
                value = snap[key]
            else:
                continue
            _put(ws, row, letter, fid, value, fmt, wrap, key)
    _auto_fit(ws, last, tpl_widths, base_height)
    for letter, fid in COLUMN_FIELDS.items():
        ws.column_dimensions[letter].hidden = ex_cols == "vis" and bool(hidden.get(fid)) and fid != "ma"
    when = version.locked_at or datetime.now()
    shown = sanitize_export_filename(file_name, f"{when:%Y%m%d}_DAN_Bao-cao-PMO_v{version.version_no}.xlsx")
    out_dir = Path(settings.EXPORTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{version.id}_{datetime.now():%Y%m%d%H%M%S%f}.xlsx"
    wb.save(path)
    return path, shown
