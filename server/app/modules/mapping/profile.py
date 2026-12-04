"""Hồ sơ của một bảng (playbook B0 + B2), làm bằng code, không bằng mắt: mỗi cột có kiểu, số ô có dữ liệu, tập nhãn và phân bố;
cả bảng có danh sách cảnh báo (cột trùng tên, cột rỗng, dòng tiêu đề không ở đầu, dòng thưa...). Chỉ ĐO, không quyết định gì:
matcher dùng số đo này làm bằng chứng, giao diện dùng để cảnh báo, và LLM chỉ nhìn số đo này chứ không nhìn file thô."""
import re
from collections import Counter

from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.generic_reader import TableMeta

CLOSED_MAX = 12  # a column with more distinct values than this is free text, not a list of labels
TOP = 8          # distinct values kept in the profile, most frequent first
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_NUM = re.compile(r"^-?\d+([.,]\d+)?%?$")
_URL = re.compile(r"^https?://", re.I)


def _frac(vals: list[str], pred) -> float:
    return sum(1 for v in vals if pred(v)) / len(vals) if vals else 0.0


def kind_of(vals: list[str]) -> str:
    """empty | date | number | email | url | code | list | text — from the non-empty values only (playbook B2: kiểu)."""
    if not vals:
        return "empty"
    if _frac(vals, lambda v: T._parse_date(v) is not None) >= 0.9:
        return "date"
    if _frac(vals, lambda v: bool(_NUM.match(v))) >= 0.9:
        return "number"
    if _frac(vals, lambda v: bool(_EMAIL.match(v))) >= 0.8:
        return "email"
    if _frac(vals, lambda v: bool(_URL.match(v))) >= 0.8:
        return "url"
    if _frac(vals, lambda v: bool(re.match(T.DEFAULT_CODE_RE, v))) >= 0.8:
        return "code"
    distinct = len(set(vals))
    if len(vals) >= 3 and 1 < distinct <= CLOSED_MAX and distinct < len(vals):
        return "list"
    return "text"


def distribution(vals: list[str]) -> list[tuple[str, int]]:
    """Distinct labels with their counts, most frequent first (the column's fingerprint)."""
    return Counter(vals).most_common()


def profile_column(name: str, vals_all: list[str]) -> dict:
    vals = [v.strip() for v in vals_all if v and v.strip()]
    dist = distribution(vals)
    return {
        "name": name, "kind": kind_of(vals), "filled": len(vals), "rows": len(vals_all), "distinct": len(dist),
        "closed": 1 < len(dist) <= CLOSED_MAX and len(dist) < len(vals) and len(vals) >= 3,
        "top": [[v[:60], n] for v, n in dist[:TOP]],
    }


def profile_table(headers: list[str], records: list[dict], meta: TableMeta | None = None, template: bool = False) -> dict:
    """template=True: mẫu báo cáo thường chỉ có tiêu đề và vài dòng ví dụ, nên không báo cột rỗng / dòng thưa (đó là bình thường)."""
    cols = [profile_column(h, [r.get(h, "") for r in records]) for h in headers]
    n = len(records)
    keys = [c["name"] for c in cols if n >= 2 and c["filled"] == n and c["distinct"] == n and c["kind"] in ("code", "text", "number")]
    return {"rows": n, "cols": cols, "key_candidates": keys[:3], "warnings": warnings_of(cols, n, meta, template)}


def _w(code: str, level: str, message: str, columns: list[str] | None = None) -> dict:
    return {"code": code, "level": level, "message": message, "columns": columns or []}


def warnings_of(cols: list[dict], n_rows: int, meta: TableMeta | None, template: bool = False) -> list[dict]:
    """Things a person should know before trusting any mapping (playbook A5, A7, B1-B3). `warn` = may corrupt the result, `info` = good to know."""
    out: list[dict] = []
    by = {c["name"]: c for c in cols}
    if meta:
        if meta.form:
            f = meta.form
            many = f" từ {f['sheets']} sheet" if f["sheets"] > 1 else ""
            out.append(_w("VERTICAL_FORM", "info", f"File là phiếu dọc (cột trái là tên trường, bên phải là nội dung). Đã xoay thành bảng ngang{many}: "
                          f"{f['records']} phiếu thành {f['records']} dòng, {f['fields']} trường thành {f['fields']} cột."))
        elif meta.header_row > 0:
            title = f" (“{meta.title_lines[0]}”)" if meta.title_lines else ""
            out.append(_w("HEADER_NOT_FIRST", "info", f"Dòng tiêu đề là dòng {meta.header_row + 1}; {meta.header_row} dòng phía trên{title} đã được bỏ qua."))
        for name, k in meta.duplicate_names.items():
            copies = [c for c in cols if re.fullmatch(re.escape(name) + r"_\d+", c["name"])]
            empty = [c["name"] for c in copies if c["filled"] == 0]
            if empty and len(empty) < len(copies):
                out.append(_w("DUP_HEADER_EMPTY_COPY", "warn", f"Có {k} cột cùng tên “{name}”, trong đó {len(empty)} cột rỗng; chỉ nên dùng cột có dữ liệu.", [c["name"] for c in copies]))
            else:
                out.append(_w("DUP_HEADER", "warn", f"Có {k} cột cùng tên “{name}”; chọn đúng cột khi nối (đã đánh số _0, _1…).", [c["name"] for c in copies]))
        if meta.unnamed_cols:
            out.append(_w("UNNAMED_COLS", "info", f"{meta.unnamed_cols} cột không có tiêu đề (đã đặt tên “Cột n”)."))
        if meta.sparse_rows and not template:
            out.append(_w("SPARSE_ROWS", "info", f"{meta.sparse_rows} dòng chỉ có 1–2 ô có dữ liệu (có thể là dòng nhóm/ghi chú, không phải bản ghi thật)."))
    empty_cols = [c["name"] for c in cols if c["filled"] == 0 and not re.search(r"_\d+$", c["name"])]
    if empty_cols and n_rows and not template:
        out.append(_w("EMPTY_COLS", "info", f"{len(empty_cols)} cột không có dữ liệu nào.", empty_cols[:10]))
    if n_rows == 0 and not template:
        out.append(_w("NO_ROWS", "warn", "Không có dòng dữ liệu nào dưới dòng tiêu đề."))
    return out
