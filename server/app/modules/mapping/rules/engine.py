"""Primitive của rule chuyển đổi (playbook 5.1). Mỗi primitive là một hàm nhỏ, thuần, kiểm được; rule chỉ được ghép các primitive này
chứ không chạy code tự do, nên rule do AI viết cũng an toàn và chạy lại được như nhau.

Trạng thái khi chạy một pipeline: `vals` = các ô nguồn của một dòng (1 ô cho 1:1/1:n, nhiều ô cho n:1) và `cur` = giá trị đang xử lý.
Mỗi bước trả về `cur` mới; bước không làm được thì ghi cảnh báo và trả chuỗi rỗng (không đoán, không bịa: playbook 1.3)."""
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

from server.app.modules.mapping import transforms as T


class RuleError(ValueError):
    """Rule sai cấu trúc: primitive không có, thiếu tham số bắt buộc, ví dụ chạy ra sai."""


@dataclass
class Step:
    value: str
    warning: str | None = None


_ZW = re.compile("[​‌‍⁠﻿]")
# một dòng "mở đầu bằng nhãn": tùy chọn gạch đầu dòng / số thứ tự / dấu * của markdown, rồi nhãn ngắn, rồi dấu hai chấm
_LABEL_LINE = re.compile(r"^\s*(?:[-*•+]\s*|\d+[.)]\s*)?\**\s*([^\n:：*]{1,40}?)\s*\**\s*[:：]")


def fold(s: str) -> str:
    """So khớp không phân biệt hoa thường/dấu/khoảng trắng thừa."""
    s = unicodedata.normalize("NFD", s or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().casefold()


def normalize_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").replace(" ", " ")
    s = _ZW.sub("", s)
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")).strip()


def label_of(line: str) -> str | None:
    m = _LABEL_LINE.match(line)
    return m.group(1).strip() if m else None


def _int(v, name: str) -> int:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        raise RuleError(f"tham số '{name}' phải là số, nhận '{v}'")


# ---------------- primitives: fn(cur, vals, **params) -> Step ----------------

def p_take(cur, vals, index=0):
    i = _int(index, "index")
    return Step(vals[i] if -len(vals) <= i < len(vals) else "")


_EMPTY_LIKE = {"", "-", "—", "tbd", "n/a", "na", "none", "null"}


def p_concat(cur, vals, sep="; ", dedupe="", split=""):
    """Gộp các ô nguồn có giá trị. dedupe=có: bỏ phần trùng (không phân biệt hoa thường/dấu/khoảng trắng); split: dấu tách từng ô thành
    nhiều phần trước khi bỏ trùng (mặc định ',' và ';' khi dedupe)."""
    sep = str(sep).replace("\\n", "\n")
    if str(dedupe).strip().lower() not in ("có", "co", "1", "true", "yes", "x"):
        return Step(sep.join(v for v in vals if v))
    pat = re.escape(str(split)) if split else r"\s*[,;]\s*"
    seen, out = set(), []
    for v in vals:
        for part in re.split(pat, v):
            part = part.strip()
            if fold(part) in _EMPTY_LIKE or fold(part) in seen:
                continue
            seen.add(fold(part))
            out.append(part)
    return Step(sep.join(out))


def p_coalesce(cur, vals):
    return Step(next((v for v in vals if v), ""))


def p_trim(cur, vals):
    return Step(cur.strip().strip("-–—:;,").strip())


def p_normalize(cur, vals, case=""):
    t = normalize_text(cur)
    c = str(case or "").strip().lower()
    if c in ("viet_hoa_dau_tu", "title"):
        t = " ".join(w[:1].upper() + w[1:].lower() for w in t.split(" "))
    elif c in ("thuong", "lower"):
        t = t.lower()
    elif c in ("hoa", "upper"):
        t = t.upper()
    elif c in ("viet_hoa_dau_cau", "sentence"):
        t = t[:1].upper() + t[1:].lower()
    return Step(t)


def p_phone(cur, vals):
    """Số điện thoại Việt Nam về dạng 10 số bắt đầu bằng 0: bỏ dấu cách, gạch, chấm, ngoặc; +84/84 đổi thành 0."""
    d = re.sub(r"\D", "", cur or "")
    if not d:
        return Step("")
    if d.startswith("84") and len(d) in (11, 12):
        d = "0" + d[2:]
    elif len(d) == 9 and not d.startswith("0"):
        d = "0" + d
    return Step(d)


def p_first_line(cur, vals):
    return Step(next((ln.strip() for ln in cur.split("\n") if ln.strip()), ""))


_BRACKET = re.compile(r"\[([^\[\]\n]{1,40})\]\s*[:：]?")
# nhãn "Từ:" nằm GIỮA dòng: đứng đầu ô / sau dấu kết câu, mở đầu bằng chữ, tối đa 4 từ, rồi dấu hai chấm (không bắt "07:30")
_INLINE_LABEL = re.compile(r"(?:^|(?<=[.;!?|]\s)|(?<=\n))\**\s*([^\W\d_][^\n:：\[\].;!?|]{0,40}?)\s*\**\s*[:：]", re.M)


def _clean_label(label: str) -> str:
    """'[Mô tả]:' / '**KPI:**' / 'Mô tả' -> 'Mô tả'."""
    return re.sub(r"^[\s\[*]+|[\s\]*:：]+$", "", str(label or ""))


def label_marks(text: str) -> list[tuple[int, int, str]]:
    """Mọi nhãn trong một ô: (vị trí bắt đầu nhãn, vị trí bắt đầu nội dung, nhãn). Nhãn trong ngoặc vuông [Mô tả] được ưu tiên:
    ô nào có nhãn ngoặc vuông thì chỉ các nhãn đó là ranh giới (dấu ':' trong câu không cắt nhầm)."""
    br = [(m.start(), m.end(), m.group(1).strip()) for m in _BRACKET.finditer(text)]
    if br:
        return br
    out = []
    for m in _INLINE_LABEL.finditer(text):
        lab = m.group(1).strip()
        if lab and len(lab.split()) <= 4:
            out.append((m.start(), m.end(), lab))
    return out


def _after_inline(text: str, want: str) -> str | None:
    marks = label_marks(text)
    for k, (_s, e, lab) in enumerate(marks):
        if fold(lab) == want:
            end = marks[k + 1][0] if k + 1 < len(marks) else len(text)
            return text[e:end].strip()
    return None


def p_after_label(cur, vals, label, until=""):
    """Phần nội dung sau nhãn `label:` cho tới nhãn kế tiếp (hoặc tới chữ `until` nếu có). Nhãn so không phân biệt hoa thường/dấu.
    Nhãn có thể đứng đầu dòng ("KPI: …") hoặc nằm giữa dòng ("[Mô tả]: … [Tác động]: …")."""
    if not cur:
        return Step("")
    want = fold(_clean_label(label))
    if not want:
        raise RuleError("thiếu tham số 'label'")
    lines = normalize_text(cur).split("\n")
    for i, ln in enumerate(lines):
        lab = label_of(ln)
        if lab is None or fold(lab) != want:
            continue
        first = ln[_LABEL_LINE.match(ln).end():].lstrip("* \t").strip()  # "**KPI:** …": dấu ** đóng nằm sau dấu hai chấm
        body = [first] if first else []
        for nxt in lines[i + 1:]:
            if label_of(nxt) is not None:
                break
            body.append(nxt)
        text = "\n".join(body).strip()
        if until:
            k = fold(text).find(fold(str(until)))
            if k >= 0:
                text = text[:k].strip()
        return Step(text)
    text = _after_inline(normalize_text(cur), want)
    if text is not None:
        if until:
            k = fold(text).find(fold(str(until)))
            if k >= 0:
                text = text[:k].strip()
        return Step(text)
    return Step("", f"không thấy nhãn “{_clean_label(label)}”")


_SECTION = re.compile(r"^\s*(\d+)[.)]\s+", re.M)


def p_section(cur, vals, n=1):
    """Mục đánh số thứ n ("1. …", "2) …") của một ô; giữ nội dung, bỏ số thứ tự."""
    want = _int(n, "n")
    marks = list(_SECTION.finditer(cur or ""))
    for k, m in enumerate(marks):
        if int(m.group(1)) == want:
            end = marks[k + 1].start() if k + 1 < len(marks) else len(cur)
            return Step(cur[m.end():end].strip())
    return Step("", f"không thấy mục {want}") if cur else Step("")


def p_split(cur, vals, sep=" - ", index=1):
    """Phần thứ `index` (đếm từ 1; -1 = phần cuối) sau khi tách theo `sep`."""
    if not cur:
        return Step("")
    sep = str(sep).replace("\\n", "\n")
    parts = [p.strip() for p in cur.split(sep)] if sep else [cur]
    i = _int(index, "index")
    k = i - 1 if i > 0 else i
    if -len(parts) <= k < len(parts) and (len(parts) > 1 or i in (1, -1)):
        return Step(parts[k])
    return Step("", f"không tách được theo “{sep}”: {cur[:30]}")


def p_regex(cur, vals, pattern, group=0):
    if not cur:
        return Step("")
    try:
        rx = re.compile(str(pattern), re.I | re.S)
    except re.error as e:
        raise RuleError(f"mẫu regex sai: {e}")
    m = rx.search(cur)
    if not m:
        return Step("", f"không khớp mẫu: {cur[:30]}")
    g = str(group)
    try:
        return Step((m.group(int(g)) if g.lstrip("-").isdigit() else m.group(g)) or "")
    except IndexError:
        raise RuleError(f"mẫu không có nhóm '{group}'")


def p_replace(cur, vals, find, repl=""):
    return Step(cur.replace(str(find).replace("\\n", "\n"), str(repl).replace("\\n", "\n")))


def p_map(cur, vals, table=None):
    if not cur:
        return Step("")
    t = {fold(k): v for k, v in (table or {}).items()}
    hit = t.get(fold(cur))
    return Step(hit) if hit is not None else Step(cur, f"giá trị chưa có trong bảng đổi: {cur}")


def parse_any_date(s: str) -> datetime | None:
    """Ngày ở mọi dạng hay gặp, kể cả số serial của Excel (playbook C3) và kiểu Jira "01/May/26 12:00 AM"."""
    s = (s or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{5}(\.\d+)?", s) and 20000 <= float(s) <= 80000:
        return datetime(1899, 12, 30) + timedelta(days=float(s))
    return T._parse_date(s)


def p_date(cur, vals, fmt="%d/%m/%Y"):
    if not cur:
        return Step("")
    d = parse_any_date(cur)
    return Step(d.strftime(str(fmt))) if d else Step(cur, f"không đọc được ngày: {cur}")


def p_const(cur, vals, value=""):
    return Step(str(value))


def p_datepart(cur, vals, part="quarter", template=""):
    """Lấy quý/tháng/tuần/năm từ một ngày. template dùng <q> quý, <m> tháng, <mm> tháng 2 chữ số, <w> tuần ISO, <y> năm; mặc định theo part."""
    if not cur:
        return Step("")
    d = parse_any_date(cur)
    if not d:
        return Step("", f"không đọc được ngày: {cur}")
    default = {"quarter": "Q<q>", "month": "<m>", "week": "W<w>", "year": "<y>"}
    if not str(template).strip() and part not in default:
        raise RuleError(f"part phải là quarter | month | week | year, nhận '{part}'")
    vals_ = {"q": str((d.month - 1) // 3 + 1), "m": str(d.month), "mm": f"{d.month:02d}", "w": str(d.isocalendar()[1]), "y": str(d.year)}
    return Step(re.sub(r"<(q|mm|m|w|y)>", lambda m: vals_[m.group(1)], str(template) or default[part]))


def p_wrap(cur, vals, prefix="", suffix=""):
    """Thêm chữ cố định trước/sau giá trị (ô trống thì giữ trống)."""
    return Step(f"{prefix}{cur}{suffix}" if cur else "")


def p_template(cur, vals, text="{0}"):
    """Ghép chữ cố định với các ô nguồn: {0}, {1}… là ô nguồn theo thứ tự (vd "KM26-{0} - {1}"). Mọi ô được nhắc tới đều trống thì ra trống."""
    idx = [int(i) for i in re.findall(r"\{(\d+)\}", str(text))]
    if not idx or not any(vals[i] for i in idx if i < len(vals)):
        return Step("")
    return Step(re.sub(r"\{(\d+)\}", lambda m: vals[int(m.group(1))] if int(m.group(1)) < len(vals) else "", str(text)))


def p_namepart(cur, vals, part="ten"):
    """Tách họ tên người Việt: ho = chữ đầu, ten = chữ cuối, dem = các chữ giữa, ho_dem = tất cả trừ chữ cuối."""
    w = cur.split()
    if not w:
        return Step("")
    if part == "ten":
        return Step(w[-1])
    if part == "ho":
        return Step(w[0] if len(w) > 1 else "")
    if part == "dem":
        return Step(" ".join(w[1:-1]))
    if part == "ho_dem":
        return Step(" ".join(w[:-1]))
    raise RuleError(f"part phải là ho | dem | ten | ho_dem, nhận '{part}'")


# ---------- số, tính toán, điều kiện, kỳ tuần, đổi dạng mã (Rule-04, 07, 08, 03) ----------

def parse_number(s: str) -> float | None:
    """'200.000.000 đ' -> 200000000; '1,234.5' -> 1234.5; '12,5%' -> 12.5; '(1.000)' -> -1000. None nếu không phải số."""
    t = (s or "").strip()
    if not t:
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = re.sub(r"(?i)\s*(vnđ|vnd|đồng|đ|usd|\$|%|₫)\s*$", "", t.strip("()")).replace(" ", "").replace("\u00a0", "")
    t = re.sub(r"(?i)^(vnđ|vnd|\$|₫)", "", t)
    if not re.fullmatch(r"[-+]?[\d.,]+", t) or not re.search(r"\d", t):
        return None
    if "," in t and "." in t:  # dấu đứng sau là dấu thập phân
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif t.count(".") > 1 or re.fullmatch(r"[-+]?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")  # 200.000.000 = dấu ngăn hàng nghìn kiểu Việt
    elif t.count(",") > 1 or re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+", t):
        t = t.replace(",", "")
    else:
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def fmt_number(v: float, decimals="") -> str:
    d = str(decimals).strip()
    if d.lstrip("-").isdigit():
        v = round(v, int(d))
        if int(d) > 0:
            return f"{v:.{int(d)}f}"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return repr(round(v, 6))


def p_number(cur, vals, decimals=""):
    if not cur:
        return Step("")
    v = parse_number(cur)
    return Step(fmt_number(v, decimals)) if v is not None else Step(cur, f"không đọc được số: {cur[:30]}")


import ast as _ast
import operator as _op
from datetime import date as _date

_BIN = {_ast.Add: _op.add, _ast.Sub: _op.sub, _ast.Mult: _op.mul, _ast.Div: _op.truediv}
_CMP = {_ast.Gt: _op.gt, _ast.GtE: _op.ge, _ast.Lt: _op.lt, _ast.LtE: _op.le, _ast.Eq: _op.eq, _ast.NotEq: _op.ne}
_FUNCS = {"max": max, "min": min, "abs": abs, "round": round}  # hàm số học an toàn cho phép trong biểu thức
_PH = re.compile(r"\{(\d+)\}|\b(today|hom_nay)\b|\{(x)\}", re.I)  # {x} = giá trị hiện tại (kết quả bước trước)


def _operand(raw: str):
    """Ô nguồn -> ngày (date) hoặc số (float); None nếu trống; str nếu không đọc được."""
    raw = (raw or "").strip()
    if not raw:
        return None
    n = parse_number(raw)
    if n is not None and not re.fullmatch(r"\d{5}", raw):
        return n
    d = parse_any_date(raw)
    if d is not None:
        return d.date()
    return n if n is not None else raw


def _bind(expr: str, vals: list[str], today: _date | None = None, cur: str | None = None):
    """Thay {0},{1},today bằng biến v0,v1,vt; trả (biểu thức python, biến) hoặc lỗi. Trống -> None (kết quả trống, không cảnh báo)."""
    env, bad = {}, []

    def sub(m):
        if m.group(1) is not None:
            i = int(m.group(1))
            val = _operand(vals[i]) if i < len(vals) else None
            env[f"v{i}"] = val
            if isinstance(val, str):
                bad.append(val)
            return f"v{i}"
        if m.group(3) is not None:
            val = _operand(cur or "")
            env["vx"] = val
            if isinstance(val, str):
                bad.append(val)
            return "vx"
        env["vt"] = today or _date.today()
        return "vt"
    py = _PH.sub(sub, str(expr))
    return py, env, bad


def _eval(node, env):
    if isinstance(node, _ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, _ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, _ast.UnaryOp) and isinstance(node.op, (_ast.USub, _ast.UAdd)):
        v = _eval(node.operand, env)
        return -v if isinstance(node.op, _ast.USub) else v
    if isinstance(node, _ast.BinOp) and type(node.op) in _BIN:
        a, b = _eval(node.left, env), _eval(node.right, env)
        if isinstance(a, _date) and isinstance(b, _date) and isinstance(node.op, _ast.Sub):
            return float((a - b).days)  # hiệu hai ngày = số ngày
        if isinstance(a, _date) and isinstance(b, float) and type(node.op) in (_ast.Add, _ast.Sub):
            return a + timedelta(days=b if isinstance(node.op, _ast.Add) else -b)
        if isinstance(a, _date) or isinstance(b, _date):
            raise RuleError("ngày chỉ trừ được cho ngày, hoặc cộng/trừ số ngày")
        return _BIN[type(node.op)](a, b)
    if isinstance(node, _ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP:
        a, b = _eval(node.left, env), _eval(node.comparators[0], env)
        return _CMP[type(node.ops[0])](a, b)
    if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name) and node.func.id in _FUNCS and not node.keywords and 1 <= len(node.args) <= 3:
        args = [_eval(a, env) for a in node.args]
        if any(isinstance(a, _date) for a in args):
            raise RuleError("max/min/abs/round chỉ dùng cho số")
        return float(_FUNCS[node.func.id](*args))
    raise RuleError("biểu thức chỉ được dùng số, {0}/{1}..., today, + - * / ( ), so sánh > < >= <= == != và max/min/abs/round")


def safe_expr(expr: str) -> _ast.Expression:
    py = _PH.sub(lambda m: "v0" if m.group(1) else "vx" if m.group(3) else "vt", str(expr))
    try:
        tree = _ast.parse(py, mode="eval")
    except SyntaxError as e:
        raise RuleError(f"biểu thức sai cú pháp: {expr}") from e
    for n in _ast.walk(tree):
        if not isinstance(n, (_ast.Expression, _ast.Constant, _ast.Name, _ast.UnaryOp, _ast.USub, _ast.UAdd, _ast.BinOp, _ast.Compare,
                              _ast.Load, _ast.Call, *_BIN, *_CMP)):
            raise RuleError(f"biểu thức có phần không cho phép: {type(n).__name__}")
        if isinstance(n, _ast.Call) and not (isinstance(n.func, _ast.Name) and n.func.id in _FUNCS and not n.keywords):
            raise RuleError("chỉ được gọi max, min, abs, round")
        if isinstance(n, _ast.Name) and not re.fullmatch(r"v\d+|vt|vx", n.id) and n.id not in _FUNCS:
            raise RuleError(f"biểu thức có tên không cho phép: {n.id}")
    return tree


def p_calc(cur, vals, expr="{0} - {1}", decimals="", div0="0", fmt="%d/%m/%Y", today=""):
    """Tính trên các ô nguồn của dòng: số (tiền '200.000.000 đ' cũng đọc được) và ngày (hiệu hai ngày = số ngày; today = hôm nay).
    Thiếu một vế thì để trống (không báo lỗi, như ô Excel còn chờ dữ liệu); chia cho 0 trả div0."""
    safe_expr(expr)
    t = parse_any_date(str(today)).date() if str(today).strip() and parse_any_date(str(today)) else None
    py, env, bad = _bind(expr, vals, t, cur)
    if bad:
        return Step("", f"không phải số/ngày: {bad[0][:30]}")
    if any(v is None for v in env.values()):
        return Step("")
    try:
        v = _eval(_ast.parse(py, mode="eval"), env)
    except ZeroDivisionError:
        return Step(str(div0))
    if isinstance(v, bool):
        return Step("1" if v else "0")
    if isinstance(v, _date):
        return Step(v.strftime(str(fmt)))
    return Step(fmt_number(v, decimals))


def p_if(cur, vals, cond, then="", other="", today="", missing=""):
    """Gắn nhãn theo điều kiện trên các ô nguồn (ví dụ "{1} > {0}" -> 'Quá hạn' / 'Đúng hạn'). then/other có thể chứa {0}, {1}.
    Thiếu dữ liệu để so thì để trống."""
    safe_expr(cond)
    t = parse_any_date(str(today)).date() if str(today).strip() and parse_any_date(str(today)) else None
    py, env, bad = _bind(cond, vals, t, cur)
    if bad:
        return Step("", f"không phải số/ngày: {bad[0][:30]}")
    if any(v is None for v in env.values()):
        return Step(str(missing or ""))  # thiếu dữ liệu để so: nhãn "khi thiếu" (vd Chưa xong) nếu có, không thì để trống
    try:
        ok = _eval(_ast.parse(py, mode="eval"), env)
    except (ZeroDivisionError, TypeError):
        return Step("", "không so sánh được")
    out = str(then if ok else other)
    return Step(re.sub(r"\{(\d+)\}", lambda m: vals[int(m.group(1))] if int(m.group(1)) < len(vals) else "", out))


def p_period(cur, vals, tag="W1", sep="\\n"):
    """Các mục gắn nhãn kỳ `tag` trong ô nhật ký ("[W1] … ; [W2] …" hoặc "Tuần 1: …"), nhiều mục cùng kỳ nối bằng sep. Kỳ không có thì trống."""
    if not cur:
        return Step("")
    want = str(tag).strip().strip("[]")
    num = re.sub(r"\D", "", want)
    mark = re.compile(r"\[\s*(W\d+|Tuần\s*\d+|Tuan\s*\d+)\s*\]\s*:?|(?:(?<=^)|(?<=[\n;|]))\s*(W\d+|Tuần\s*\d+|Tuan\s*\d+)\s*[:：]", re.I)
    marks = list(mark.finditer(cur))
    parts = []
    for k, m in enumerate(marks):
        lab = m.group(1) or m.group(2)
        if re.sub(r"\D", "", lab) != num:
            continue
        end = marks[k + 1].start() if k + 1 < len(marks) else len(cur)
        txt = cur[m.end():end].strip().strip(";|,").strip()
        if txt:
            parts.append(txt)
    return Step(str(sep).replace("\\n", "\n").join(parts))


def p_reformat(cur, vals, pattern, template):
    r"""Đổi dạng theo mẫu: khớp regex `pattern` rồi ghép lại theo `template` dùng {1}, {2}… là các nhóm (ví dụ
    'GSM-HN-APP-2026-0142' với ^\w+-(\w+)-(\w+)-\d+-(\d+) và '{1} / {2} #{3}' -> 'HN / APP #0142')."""
    if not cur:
        return Step("")
    try:
        rx = re.compile(str(pattern), re.I)
    except re.error as e:
        raise RuleError(f"mẫu regex sai: {e}")
    m = rx.search(cur)
    if not m:
        return Step("", f"không khớp mẫu: {cur[:30]}")
    try:
        return Step(re.sub(r"\{(\d+)\}", lambda g: m.group(int(g.group(1))) or "", str(template)))
    except IndexError:
        raise RuleError("template dùng nhóm không có trong mẫu")


def parse_table(table) -> dict:
    """Bảng đổi: dict, chuỗi JSON, hoặc 'Open=>Mở mới; In Progress=>Đang xử lý'."""
    if isinstance(table, dict):
        return {str(k): str(v) for k, v in table.items()}
    t = str(table or "").strip()
    if not t:
        return {}
    if t.startswith("{"):
        import json
        try:
            return {str(k): str(v) for k, v in json.loads(t).items()}
        except ValueError:
            raise RuleError("bảng đổi không phải JSON hợp lệ")
    out = {}
    for part in re.split(r"\s*[;\n]\s*", t):
        if "=>" in part:
            k, v = part.split("=>", 1)
            out[k.strip()] = v.strip()
    return out


def p_lookup(cur, vals, table=None, keep="có"):
    """Đổi giá trị theo từ điển; giá trị lạ giữ nguyên (keep=có) kèm cảnh báo, hoặc để trống (keep=không)."""
    if not cur:
        return Step("")
    t = {fold(k): v for k, v in parse_table(table).items()}
    hit = t.get(fold(cur))
    if hit is not None:
        return Step(hit)
    return Step(cur if str(keep).strip().lower() in ("có", "co", "1", "true", "yes") else "", f"giá trị ngoài danh mục: {cur}")


def _cases(cases) -> list[tuple[str, str]]:
    """'{x} >= 4.5 => Hài lòng cao; {x} >= 3.5 => Bình thường' hoặc [[cond, nhãn], …] hoặc [{cond, then}, …]."""
    if isinstance(cases, str):
        out = []
        for part in re.split(r"\s*;\s*|\n", cases):
            if "=>" in part:
                c, _, lb = part.partition("=>")
                out.append((c.strip(), lb.strip()))
        return out
    if isinstance(cases, list):
        out = []
        for x in cases:
            if isinstance(x, (list, tuple)) and len(x) == 2:
                out.append((str(x[0]), str(x[1])))
            elif isinstance(x, dict) and x.get("cond"):
                out.append((str(x["cond"]), str(x.get("then", ""))))
        return out
    return []


def p_case(cur, vals, cases, other="", missing="", today=""):
    """Gắn nhãn nhiều nhánh: thử lần lượt từng điều kiện, đúng cái nào lấy nhãn đó; không cái nào đúng -> other; thiếu dữ liệu -> missing.
    Điều kiện dùng {0},{1}… (ô nguồn), {x} (kết quả bước trước, vd điểm trung bình vừa tính) và today."""
    rows = _cases(cases)
    if not rows:
        raise RuleError("case cần cases dạng 'điều kiện => nhãn; …'")
    for cond, _label in rows:
        safe_expr(cond)  # kiểm hết các điều kiện trước, không chỉ nhánh chạy tới
    t = parse_any_date(str(today)).date() if str(today).strip() and parse_any_date(str(today)) else None
    for cond, label in rows:
        py, env, bad = _bind(cond, vals, t, cur)
        if bad:
            return Step("", f"không phải số/ngày: {bad[0][:30]}")
        if any(v is None for v in env.values()):
            return Step(str(missing or ""))
        try:
            if _eval(_ast.parse(py, mode="eval"), env):
                return Step(re.sub(r"\{x\}", cur or "", re.sub(r"\{(\d+)\}", lambda m: vals[int(m.group(1))] if int(m.group(1)) < len(vals) else "", label)))
        except (ZeroDivisionError, TypeError):
            return Step("", "không so sánh được")
    return Step(str(other or ""))


PRIMITIVES = {
    "take": (p_take, ()), "concat": (p_concat, ()), "coalesce": (p_coalesce, ()), "trim": (p_trim, ()), "normalize": (p_normalize, ()), "phone": (p_phone, ()),
    "first_line": (p_first_line, ()), "after_label": (p_after_label, ("label",)), "section": (p_section, ()), "split": (p_split, ()),
    "regex": (p_regex, ("pattern",)), "replace": (p_replace, ("find",)), "map": (p_map, ()), "date": (p_date, ()), "const": (p_const, ()),
    "number": (p_number, ()), "calc": (p_calc, ("expr",)), "if": (p_if, ("cond",)), "case": (p_case, ("cases",)), "period": (p_period, ()),
    "reformat": (p_reformat, ("pattern", "template")), "lookup": (p_lookup, ()),
    "template": (p_template, ()), "datepart": (p_datepart, ()), "wrap": (p_wrap, ()), "namepart": (p_namepart, ()),
}
PRIMITIVE_DOC = {
    "take": "lấy ô nguồn thứ index (0 = cột đầu)", "concat": "gộp mọi ô nguồn có giá trị, ngăn bằng sep", "coalesce": "lấy ô nguồn đầu tiên có giá trị",
    "trim": "bỏ khoảng trắng và dấu thừa ở hai đầu", "normalize": "chuẩn hóa Unicode, NBSP, ký tự vô hình, khoảng trắng; case = viet_hoa_dau_tu | thuong | hoa | viet_hoa_dau_cau để đổi kiểu chữ",
    "phone": "số điện thoại về 10 số bắt đầu bằng 0 (bỏ dấu cách/gạch, +84 thành 0)",
    "first_line": "lấy dòng đầu tiên có chữ", "after_label": "lấy nội dung sau nhãn 'label:' tới nhãn kế tiếp (until = chữ dừng)",
    "section": "lấy mục đánh số thứ n ('1.', '2)')", "split": "tách theo sep, lấy phần thứ index (đếm từ 1, -1 = cuối)",
    "regex": "lấy phần khớp pattern (group = số hoặc tên nhóm)", "replace": "thay chữ find bằng repl", "map": "đổi giá trị theo table {từ: thành}",
    "date": "đọc ngày ở mọi dạng (kể cả serial Excel) rồi ghi theo fmt", "const": "ghi giá trị cố định value",
    "number": "đọc số/tiền ('200.000.000 đ', '1,234.5', '15%') thành số thuần, decimals = số lẻ",
    "calc": "tính expr trên các ô nguồn: {0},{1}… là ô nguồn theo thứ tự, {x} = kết quả bước trước, today = hôm nay; max/min/round; + - * / ( ); hiệu hai ngày = số ngày; thiếu vế thì trống; div0 khi chia 0",
    "if": "gắn nhãn HAI nhánh: cond so sánh (> < >= <= == !=) trên {0},{1}…/{x}/today (ba nhánh trở lên dùng case); đúng -> then, sai -> other, thiếu dữ liệu -> missing",
    "case": "gắn nhãn NHIỀU NHÁNH theo ngưỡng: cases = \"{x} >= 4.5 => Hài lòng cao; {x} >= 3.5 => Bình thường\" (thử lần lượt), other = nhãn còn lại, missing = khi thiếu dữ liệu. {x} = kết quả bước trước (vd sau calc trung bình), {0},{1}… = ô nguồn",
    "period": "lấy các mục gắn nhãn kỳ tag (W1/[W1]/Tuần 1) trong ô nhật ký, nối bằng sep",
    "reformat": "khớp regex pattern rồi ghép lại theo template dùng {1},{2}… là nhóm bắt được",
    "datepart": "lấy quý/tháng/tuần/năm từ ngày: part = quarter | month | week | year, template ghép <q> <m> <mm> <w> <y> (vd Q<q>/<y>)",
    "template": "ghép chữ cố định với các ô nguồn: text như \"KM26-{0} - {1}\" ({0},{1}… là ô nguồn theo thứ tự)",
    "wrap": "thêm chữ cố định prefix/suffix quanh giá trị (ô trống giữ trống)",
    "namepart": "tách họ tên: part = ho (chữ đầu) | dem (giữa) | ten (chữ cuối) | ho_dem (trừ chữ cuối)",
    "lookup": "đổi theo từ điển table {từ: thành}; giá trị lạ giữ nguyên (keep=có) kèm cảnh báo",
}


def _fill(v, args: dict):
    if isinstance(v, str):
        return re.sub(r"\{(\w+)\}", lambda m: str(args[m.group(1)]) if m.group(1) in args else ("" if not (m.group(1).isdigit() or m.group(1) == "x") else m.group(0)), v)
    if isinstance(v, dict):
        return {k: _fill(x, args) for k, x in v.items()}
    return v


def check_pipeline(pipeline) -> None:
    if not isinstance(pipeline, list) or not pipeline:
        raise RuleError("pipeline phải là danh sách bước, không được rỗng")
    for i, st in enumerate(pipeline, 1):
        if not isinstance(st, dict) or "op" not in st:
            raise RuleError(f"bước {i} thiếu 'op'")
        if st["op"] not in PRIMITIVES:
            raise RuleError(f"bước {i}: primitive '{st['op']}' không có (chỉ dùng: {', '.join(PRIMITIVES)})")
        for req in PRIMITIVES[st["op"]][1]:
            if req not in st:
                raise RuleError(f"bước {i} ({st['op']}): thiếu '{req}'")


def run_pipeline(pipeline: list[dict], values: list[str], args: dict | None = None) -> Step:
    vals = [(v or "").strip() for v in values]
    cur = vals[0] if vals else ""
    warning = None
    for st in pipeline:
        fn, _ = PRIMITIVES[st["op"]]
        params = {k: _fill(v, args or {}) for k, v in st.items() if k != "op"}
        try:
            out = fn(cur, vals, **params)
        except TypeError as e:
            raise RuleError(f"{st['op']}: tham số không hợp lệ ({e})")
        cur = out.value
        warning = warning or out.warning
        if warning and not cur:
            break
    return Step(cur, warning)
