"""Small closed set of value transforms behind the "before -> after" preview. AI picks one; code runs it."""
import re
from dataclasses import dataclass
from datetime import datetime

from server.app.modules.mapping.normalizer import _key

KINDS = ("copy", "cut_code", "drop_code", "email_to_name", "value_map", "join", "date", "empty", "rule", "const", "pipeline", "auto", "ai")
# ai = V-LLM đọc chữ tự do của từng dòng để phân loại / tóm tắt / trích ý (params: task, labels, guide, many) — xem server/app/ai/row_ai.py
# rule  = chạy một rule .md có tên (params: rule, args) — xem rules/; const = ghi giá trị cố định (params: value), dùng cho ô mẫu có sẵn nội dung
# pipeline = chuỗi bước ghép từ các primitive an toàn của rules/engine.py (params: steps=[{op, ...}]), do AI soạn khi không rule nào vừa;
#            chỉ primitive có thật mới chạy, nên an toàn như rule .md (không chạy code tự do)
DEFAULT_CODE_RE = r"^[A-Za-z]{2,}[-_]?\d+"
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                 "%d.%m.%Y", "%d/%b/%y %I:%M %p", "%d/%b/%Y %I:%M %p", "%d/%b/%y", "%d/%b/%Y", "%d-%b-%Y", "%b %d, %Y")  # Jira: 01/May/26 12:00 AM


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
    if kind == "const":
        return Result(str(p.get("value") or ""))
    if kind == "auto":  # cột tự sinh, không lấy từ nguồn: stt = số thứ tự dòng (1, 2, 3…), today = ngày hôm nay theo fmt
        if p.get("what") == "stt":
            return Result(str(int(p.get("_row", 0)) + 1))
        if p.get("what") == "today":
            return Result(datetime.now().strftime(p.get("fmt") or "%d/%m/%Y"))
        return Result("", f"cột tự sinh không rõ loại: {p.get('what')}")
    if kind == "ai":  # một ô lẻ (xem trước khi so khớp): chỉ lấy kết quả đã nhớ; cả cột thì convert_run gọi V-LLM theo lô
        from server.app.ai.row_ai import run_column
        value, warning = run_column(p, [vals], p.get("_names"), offline=True)[0]
        return Result(value, warning)
    if kind == "pipeline":
        from server.app.modules.mapping.rules.engine import RuleError, check_pipeline, run_pipeline
        steps = p.get("steps") or []
        try:
            check_pipeline(steps)
            st = run_pipeline(steps, vals)
        except RuleError as e:
            return Result("", f"chuỗi bước lỗi: {e}")
        return Result(st.value, st.warning)
    if kind == "rule":
        from server.app.modules.mapping.rules import RuleError, get_rule, run_rule  # rules/ dùng transforms nên import muộn
        rule = get_rule(str(p.get("rule") or ""))
        if rule is None:
            return Result("", f"không có rule “{p.get('rule')}”")
        try:
            st = run_rule(rule, p.get("args") or {}, vals)
        except RuleError as e:
            return Result("", f"rule “{rule.name}” lỗi: {e}")
        return Result(st.value, st.warning)
    if not first:
        return Result("")
    if kind in ("cut_code", "drop_code"):
        m = _code_re(p).match(first)
        if not m:
            return Result(first if kind == "drop_code" else "", f"không thấy mã ở đầu: {first[:30]}")
        return Result(m.group(0) if kind == "cut_code" else first[m.end():].lstrip(" -–—:_\t"))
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
