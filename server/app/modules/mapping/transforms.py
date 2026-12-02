"""Small closed set of value transforms behind the "before -> after" preview. AI picks one; code runs it."""
import re
from dataclasses import dataclass
from datetime import datetime

from server.app.modules.mapping.normalizer import _key

KINDS = ("copy", "cut_code", "drop_code", "email_to_name", "value_map", "join", "date", "empty")
DEFAULT_CODE_RE = r"^[A-Za-z]{2,}[-_]?\d+"
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S")


@dataclass
class Result:
    value: str
    warning: str | None = None  # set when the input could not be transformed and was passed through or blanked


def _code_re(params: dict) -> re.Pattern:
    return re.compile(params.get("code_re") or DEFAULT_CODE_RE)


def _parse_date(s: str) -> datetime | None:
    s = s.strip()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    return None


def apply(kind: str, values: list[str], params: dict | None = None) -> Result:
    """values = the source cells of one row (1 for most kinds, n for join)."""
    p = params or {}
    if kind not in KINDS:
        raise ValueError(f"unknown transform: {kind}")
    vals = [(v or "").strip() for v in values]
    first = vals[0] if vals else ""
    if kind == "empty":
        return Result("")
    if kind == "copy":
        return Result(first)
    if kind == "join":
        return Result((p.get("sep") or "; ").join(v for v in vals if v))
    if not first:
        return Result("")
    if kind in ("cut_code", "drop_code"):
        m = _code_re(p).match(first)
        if not m:
            return Result(first if kind == "drop_code" else "", f"không thấy mã ở đầu: {first[:30]}")
        return Result(m.group(0) if kind == "cut_code" else first[m.end():].lstrip(" -:_\t"))
    if kind == "email_to_name":
        table = {k.casefold(): v for k, v in (p.get("names") or {}).items()}
        hit = table.get(first.casefold())
        if hit:
            return Result(hit)
        return Result(first, f"chưa có tên cho {first}")
    if kind == "value_map":
        table = {_key(k): v for k, v in (p.get("table") or {}).items()}
        hit = table.get(_key(first))
        return Result(hit) if hit is not None else Result(first, f"giá trị chưa có trong bảng đổi: {first}")
    if kind == "date":
        d = _parse_date(first)
        if d is None:
            return Result(first, f"không đọc được ngày: {first}")
        return Result(d.strftime(p.get("fmt") or "%d/%m/%Y"))
    raise AssertionError(kind)
